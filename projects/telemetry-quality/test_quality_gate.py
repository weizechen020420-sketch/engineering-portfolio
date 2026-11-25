import csv
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from continuity_benchmark import SOURCE, audit_noaa, run
from quality_gate import Policy, inspect_recording
from telemetry_quality import Sample, Settings, scan


ROOT = Path(__file__).resolve().parent


def recording(count=32):
    return [Sample("probe-a", i, i * 10, (i % 4) / 10) for i in range(count)]


class QualityGateTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(width=16)

    def test_partial_freeze_crosses_report_windows(self):
        rows = recording()
        for index in range(12, 20):
            rows[index] = replace(rows[index], value=0.18)
        replies = inspect_recording(reversed(rows), self.settings, Policy())
        self.assertFalse(any(window.reasons for window in scan(rows, self.settings)))
        self.assertEqual([reply.window.reasons for reply in replies], [("flatline",)] * 2)
        self.assertEqual(replies[0].plateaus, replies[1].plateaus)
        plateau, = replies[0].plateaus
        self.assertEqual((plateau.first_index, plateau.last_index), (12, 19))

    def test_clock_change_at_boundary_has_single_receiving_window(self):
        rows = recording()
        rows[16:] = [replace(row, time_ms=row.time_ms + 2) for row in rows[16:]]
        first, second = inspect_recording(rows, self.settings, Policy())
        self.assertEqual(first.timings, ())
        issue, = second.timings
        self.assertEqual((issue.previous_index, issue.index, issue.error_ms), (15, 16, 2))

    def test_low_amplitude_does_not_match_exact_plateau(self):
        rows = [replace(row, value=row.value * 0.001) for row in recording(16)]
        result, = inspect_recording(rows, self.settings, Policy())
        self.assertEqual(result.window.reasons, ())
        old, = scan(rows, self.settings)
        self.assertEqual(old.reasons, ("flatline",))

    def test_conflicting_value_breaks_repeat_evidence(self):
        rows = [replace(row, value=0.2) for row in recording(16)]
        rows.extend([replace(rows[7], value=0.33), replace(rows[8], value=0.33)])
        result, = inspect_recording(rows, self.settings, Policy())
        self.assertEqual(result.plateaus, ())
        self.assertEqual(result.window.reasons, ("duplicate_samples", "conflicting_samples"))

    def test_partial_edges_preserve_internal_missing_dates(self):
        rows = [row for row in recording(20)[2:] if row.index != 8]
        first, last = inspect_recording(rows, self.settings, Policy(partial_edges=True))
        self.assertEqual((first.window.expected, first.window.missing_samples), (14, 1))
        self.assertEqual((last.window.expected, last.window.missing_samples), (4, 0))

    def test_cli_writes_report_before_failing_flag_limit(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "recording.csv"
            with path.open("w", newline="") as output:
                writer = csv.writer(output)
                writer.writerow(("sensor", "index", "time_ms", "value"))
                writer.writerows((row.sensor, row.index, row.time_ms, 0.2) for row in recording(16))
            result = subprocess.run(
                [sys.executable, str(ROOT / "quality_gate.py"), str(path),
                 "--window", "16", "--max-flagged", "0"],
                capture_output=True, text=True, check=False,
            )
        self.assertEqual(result.returncode, 3)
        self.assertEqual(json.loads(result.stdout)["counts"], {"flatline": 1})

    def test_real_trace_snapshot_and_benchmark_totals(self):
        digest = hashlib.sha256(SOURCE.read_bytes()).hexdigest()
        self.assertEqual(digest, "f458960e2621dd47547442cfbfd72a1d2532581c34726365d7292a555ac2eb2b")
        report = audit_noaa()
        self.assertEqual(report["real_trace"]["rows"], 336)
        self.assertEqual(report["real_trace"]["absent_dates"], 30)
        injected = report["injected_faults_on_trace_copy"]
        self.assertEqual(injected["expected_plateau_windows"], injected["observed_plateau_windows"])
        self.assertEqual(injected["affected_cadence_pairs"], 2)
        results = run(7919)["stress"]
        self.assertEqual(results["window_local_checks"]["true_positive_windows"], 72)
        self.assertEqual(results["continuity_gate"]["true_positive_windows"], 168)
        self.assertEqual(results["continuity_gate"]["false_positive_windows"], 4)
