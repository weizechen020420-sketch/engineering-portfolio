import csv
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from release_review import (Case, FIELDS, MANUAL, Policy, gate_report, html_report,
                            read_cases, require_distinct_paths)


def example():
    return [
        Case("a", "billing", "g1", "billing", "shipping", "billing"),
        Case("b", "billing", "g1", "billing", "billing", MANUAL),
        Case("c", "mixed", "g2", MANUAL, "billing", MANUAL),
        Case("d", "mixed", "g3", "shipping", "shipping", "billing"),
        Case("e", "mixed", "g3", "shipping", "shipping", "shipping"),
    ]


def write_cases(path, cases):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(FIELDS)
        writer.writerows(tuple(getattr(case, field) for field in FIELDS) for case in cases)


class GateTests(unittest.TestCase):
    def test_wrong_route_and_review_have_distinct_costs(self):
        report = gate_report(example(), Policy())
        self.assertEqual(report["baseline"], {"wrong_auto": 2, "manual": 0, "total_cost": 10})
        self.assertEqual(report["candidate"], {"wrong_auto": 1, "manual": 2, "total_cost": 7})

    def test_manual_budget_can_block_a_lower_cost_candidate(self):
        report = gate_report(example(), Policy(max_additional_reviews=1))
        self.assertEqual(report["decision"], "hold")
        self.assertEqual(report["paired_cost_delta"], -3)
        self.assertIn("Additional manual reviews exceeded the queue budget.", report["findings"])

    def test_slice_budget_can_block_a_globally_better_candidate(self):
        report = gate_report(example(), Policy(max_new_errors_per_slice=0, min_slice_cases=3))
        self.assertEqual(report["decision"], "hold")
        self.assertEqual(report["findings"], ["mixed exceeded the new-error budget."])
        self.assertEqual(report["slices"]["mixed"]["new_wrong"], ["d"])
        self.assertEqual(report["slices"]["mixed"]["removed_wrong"], ["c"])

    def test_better_candidate_can_pass(self):
        self.assertEqual(gate_report(example(), Policy())["decision"], "pass")

    def test_order_does_not_change_cohort_or_bootstrap(self):
        self.assertEqual(gate_report(example(), Policy()), gate_report(list(reversed(example())), Policy()))

    def test_label_edits_change_cohort_digest(self):
        cases = example()
        other = cases[:]
        other[0] = Case("a", "billing", "g1", "shipping", "shipping", "billing")
        self.assertNotEqual(gate_report(cases, Policy())["cohort_sha256"],
                            gate_report(other, Policy())["cohort_sha256"])

    def test_single_group_does_not_report_an_interval(self):
        report = gate_report(example()[:2], Policy())
        self.assertIsNone(report["group_bootstrap_mean_delta_95pct"])

    def test_duplicate_cases_are_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "case.csv"
            write_cases(path, example() + [example()[0]])
            with self.assertRaisesRegex(ValueError, "duplicate case ID"):
                read_cases(path)

    def test_slice_names_and_case_ids_are_escaped_in_html(self):
        report = gate_report([Case("<img>", "<b>", "g1", "A", "A", "B")], Policy())
        rendered = html_report(report)
        self.assertIn("&lt;b&gt;", rendered)
        self.assertIn("&lt;img&gt;", rendered)
        self.assertNotIn("<img>", rendered)

    def test_cli_emits_review_artifacts_before_blocking(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            cases, output, html = (root / name for name in ("cases.csv", "result.json", "result.html"))
            write_cases(cases, example())
            result = subprocess.run([
                sys.executable, "-B", "release_review.py", str(cases), "--output", str(output),
                "--html", str(html), "--max-additional-reviews", "1", "--enforce",
            ], capture_output=True, text=True)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertEqual(json.loads(output.read_text())["decision"], "hold")
            self.assertIn("Decision · HOLD", html.read_text())

    def test_cli_keeps_csv_when_output_is_an_alias(self):
        with tempfile.TemporaryDirectory() as temp:
            cases = Path(temp) / "cases.csv"
            write_cases(cases, example())
            original = cases.read_bytes()
            alias = Path(temp) / "alias.csv"
            os.link(cases, alias)
            result = subprocess.run([
                sys.executable, "-B", "release_review.py", str(cases), "--output", str(alias)
            ], capture_output=True, text=True)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(cases.read_bytes(), original)

    def test_outputs_must_be_different(self):
        with self.assertRaisesRegex(ValueError, "separate files"):
            require_distinct_paths(Path("input.csv"), Path("out"), Path("out"))


if __name__ == "__main__":
    unittest.main()
