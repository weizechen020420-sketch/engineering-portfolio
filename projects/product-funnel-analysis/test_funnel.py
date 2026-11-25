import csv
import tempfile
import unittest
from pathlib import Path

from funnel import FIELDS, analyze
from mix_shift import ACTIVATION, CONVERSION, END, EXPOSURE, FIRST_CUTOFF, LATER_CUTOFF, START, simulate


class FunnelTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.events = Path(directory.name) / "events.csv"

    def write(self, rows):
        with self.events.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(FIELDS)
            writer.writerows(rows)

    def test_mix_shift_reverses_comparison(self):
        result = simulate(self.events)
        arms = result["later_cutoff"]["variants"]
        self.assertEqual(arms["A"]["conversion_pct"], 64)
        self.assertEqual(arms["B"]["conversion_pct"], 36)
        for market in ("APAC", "EMEA"):
            self.assertGreater(arms["B"]["markets"][market]["conversion_pct"], arms["A"]["markets"][market]["conversion_pct"])
        self.assertEqual(arms["A"]["standardized_conversion_pct"], 47.5)
        self.assertEqual(arms["B"]["standardized_conversion_pct"], 52.5)

    def test_late_arrival_updates_numerator_without_double_counting(self):
        result = simulate(self.events)
        first, later = result["first_cutoff"], result["later_cutoff"]
        self.assertEqual(first["data_quality"]["unavailable_rows"], 4)
        self.assertEqual(later["data_quality"]["unavailable_rows"], 0)
        self.assertEqual(later["data_quality"]["repeat_rows_collapsed"], 1)
        self.assertEqual(later["data_quality"]["conflicting_ids"], 1)
        self.assertEqual(later["data_quality"]["crossover_units"], 1)
        self.assertEqual(later["data_quality"]["eligible_units"], 200)
        for arm in ("A", "B"):
            self.assertEqual(first["variants"][arm]["exposed"], later["variants"][arm]["exposed"])
            self.assertEqual(later["variants"][arm]["converted"] - first["variants"][arm]["converted"], 2)
        self.assertIsNone(first["unit_trace"]["conversion_time"])
        self.assertIsNotNone(later["unit_trace"]["conversion_time"])
        self.assertEqual(later["unit_trace"]["conversion_id"], "A-APAC-00-c")
        self.assertEqual(later["unit_trace"]["activation_id"], "A-APAC-00-a")
        self.assertEqual(later["unit_trace"]["variant"], "A")

    def test_conversion_must_follow_activation_and_land_within_window(self):
        late = "2027-01-02T12:00:01Z"
        self.write([
            ("x", "one", "exposure", EXPOSURE, EXPOSURE, "A", "APAC"),
            ("a", "one", "activation", CONVERSION, CONVERSION, "", ""),
            ("c-before", "one", "conversion", ACTIVATION, ACTIVATION, "", ""),
            ("c-same", "one", "conversion", CONVERSION, CONVERSION, "", ""),
            ("c-after", "one", "conversion", late, late, "", ""),
        ])
        report = analyze(self.events, START, END, FIRST_CUTOFF)
        self.assertEqual(report["variants"]["A"]["activated"], 1)
        self.assertEqual(report["variants"]["A"]["converted"], 0)

    def test_immature_cohort_is_excluded_until_the_deadline(self):
        self.write([("x", "one", "exposure", EXPOSURE, EXPOSURE, "A", "APAC")])
        report = analyze(self.events, START, END, "2027-01-02T11:59:59Z")
        self.assertEqual(report["data_quality"]["immature_units"], 1)
        self.assertEqual(report["variants"], {})
        at_deadline = analyze(self.events, START, END, "2027-01-02T12:00:00Z")
        self.assertEqual(at_deadline["variants"]["A"]["exposed"], 1)

    def test_standardized_rate_requires_all_pooled_markets(self):
        self.write([
            ("x", "one", "exposure", EXPOSURE, EXPOSURE, "A", "APAC"),
            ("y", "two", "exposure", EXPOSURE, EXPOSURE, "B", "EMEA"),
        ])
        report = analyze(self.events, START, END, LATER_CUTOFF)
        self.assertIsNone(report["variants"]["A"]["standardized_conversion_pct"])
        self.assertIsNone(report["variants"]["B"]["standardized_conversion_pct"])

    def test_same_timestamp_tie_and_window_boundary_are_stable(self):
        deadline = "2027-01-02T12:00:00Z"
        self.write([
            ("z-exposure", "one", "exposure", "2027-01-01T20:00:00+08:00", EXPOSURE, "B", "APAC"),
            ("a-exposure", "one", "exposure", EXPOSURE, EXPOSURE, "A", "APAC"),
            ("z-activation", "one", "activation", ACTIVATION, ACTIVATION, "", ""),
            ("a-activation", "one", "activation", ACTIVATION, ACTIVATION, "", ""),
            ("z-conversion", "one", "conversion", deadline, deadline, "", ""),
            ("a-conversion", "one", "conversion", deadline, deadline, "", ""),
            ("next", "two", "exposure", END, END, "B", "APAC"),
        ])
        report = analyze(self.events, START, END, FIRST_CUTOFF, audit_unit="one")
        self.assertEqual(report["data_quality"]["eligible_units"], 1)
        self.assertEqual(report["variants"]["A"]["converted"], 1)
        trace = report["unit_trace"]
        self.assertEqual(trace["exposure_id"], "a-exposure")
        self.assertEqual(trace["activation_id"], "a-activation")
        self.assertEqual(trace["conversion_id"], "a-conversion")
        self.assertEqual(trace["conversion_time"], trace["deadline"])
        self.assertTrue(trace["crossover"])

    def test_late_conflicting_payload_changes_only_the_later_report(self):
        self.write([
            ("x", "one", "exposure", EXPOSURE, EXPOSURE, "A", "APAC"),
            ("a", "one", "activation", ACTIVATION, ACTIVATION, "", ""),
            ("c", "one", "conversion", CONVERSION, CONVERSION, "", ""),
            ("c", "one", "activation", CONVERSION, LATER_CUTOFF, "", ""),
        ])
        early = analyze(self.events, START, END, FIRST_CUTOFF)
        later = analyze(self.events, START, END, LATER_CUTOFF)
        self.assertEqual(early["variants"]["A"]["converted"], 1)
        self.assertEqual(early["data_quality"]["conflicting_ids"], 0)
        self.assertEqual(later["variants"]["A"]["converted"], 0)
        self.assertEqual(later["data_quality"]["conflicting_ids"], 1)

    def test_invalid_input_carries_line_number(self):
        self.write([("x", "one", "exposure", ACTIVATION, EXPOSURE, "A", "APAC")])
        with self.assertRaisesRegex(ValueError, "line 2.*precedes"):
            analyze(self.events, START, END, FIRST_CUTOFF)


if __name__ == "__main__":
    unittest.main()
