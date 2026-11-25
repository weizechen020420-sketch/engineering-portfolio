import csv
from dataclasses import replace
from pathlib import Path
import tempfile
import unittest

from benchmark import evaluate, recording
from telemetry_quality import Sample, Settings, read_samples, scan


def make_window(sensor="probe-a", start=0):
    return [
        Sample(sensor, index, index * 10, (index % 3) / 10)
        for index in range(start, start + 16)
    ]


class WindowTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(width=16)

    def test_out_of_order_rows_are_sorted_without_triggering_an_alarm(self):
        samples = make_window()
        report, = scan(reversed(samples), self.settings)
        self.assertEqual(report.observed, 16)
        self.assertEqual(report.reasons, ())

    def test_duplicate_does_not_hide_missing_index(self):
        samples = make_window()
        del samples[3]
        samples.append(samples[5])
        report, = scan(samples, self.settings)
        self.assertEqual(report.duplicate_samples, 1)
        self.assertEqual(report.conflicting_indices, 0)
        self.assertEqual(report.missing_samples, 1)
        self.assertEqual(report.timing_errors, 0)

    def test_conflicting_repeat_keeps_clipping_evidence_in_any_order(self):
        samples = [replace(sample, value=0.0) for sample in make_window()]
        samples.extend([replace(samples[4], value=1.0)] * 2)
        report, = scan(samples, self.settings)
        self.assertEqual([report], scan(reversed(samples), self.settings))
        self.assertEqual(report.duplicate_samples, 2)
        self.assertEqual(report.conflicting_indices, 1)
        self.assertEqual(report.clipping_samples, 1)
        self.assertEqual(report.value_span, 1.0)
        self.assertEqual(report.reasons, ("duplicate_samples", "conflicting_samples", "clipping"))

    def test_clipping_and_timing_can_be_reported_together(self):
        samples = make_window()
        samples[4] = replace(samples[4], time_ms=44, value=1.0)
        report, = scan(samples, self.settings)
        self.assertEqual(report.reasons, ("irregular_timing", "clipping"))
        self.assertEqual(report.timing_errors, 2)
        self.assertEqual(report.clipping_samples, 1)

    def test_sparse_recording_reports_empty_window_in_observed_range(self):
        samples = make_window() + make_window(start=32)
        reports = scan(samples, self.settings)
        self.assertEqual([report.start_index for report in reports], [0, 16, 32])
        self.assertEqual(reports[1].missing_samples, 16)

    def test_sensor_streams_stay_independent(self):
        reports = scan(make_window() + make_window(sensor="probe-b"), self.settings)
        self.assertEqual([report.sensor for report in reports], ["probe-a", "probe-b"])
        self.assertTrue(all(report.observed == 16 for report in reports))

    def test_rejects_unbounded_span(self):
        samples = [
            Sample("probe-a", 0, 0, 0.1),
            Sample("probe-a", 10**12, 10**13, 0.1),
        ]
        with self.assertRaisesRegex(ValueError, "Window span"):
            scan(samples, self.settings)

    def test_bad_value_reports_csv_line_number(self):
        with tempfile.TemporaryDirectory() as directory:
            filename = Path(directory) / "samples.csv"
            with filename.open("w", newline="") as handle:
                writer = csv.writer(handle)
                writer.writerow(("sensor", "index", "time_ms", "value"))
                writer.writerow(("probe-a", "0", "0.0", "nan"))
            with self.assertRaisesRegex(ValueError, "line 2"):
                list(read_samples(filename))

    def test_reference_benchmark_is_reproducible(self):
        settings = Settings()
        rows, labels = recording(2027, settings)
        results = evaluate(rows, labels, settings)
        self.assertEqual(results["range_only"]["true_positive"], 16)
        self.assertEqual(results["window_checks"]["true_positive"], 80)
        self.assertEqual(results["window_checks"]["false_positive"], 0)
        self.assertTrue(all(count == 16 for count in results["matching_reason"].values()))


if __name__ == "__main__":
    unittest.main()
