import json
from pathlib import Path
import tempfile
import unittest

import benchmark
from benchmark_data import OOS, Ticket, clinc_benchmark, offline_fixture


class RoutingBenchmarkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows, cls.source = offline_fixture()
        cls.report = benchmark.evaluate(cls.rows, cls.source)

    def test_fixture_keeps_scenarios_in_one_split(self):
        groups = {}
        for row in self.rows:
            groups.setdefault(row.group, set()).add(row.split)
        self.assertTrue(all(len(splits) == 1 for splits in groups.values()))
        self.assertEqual(self.report["split_sizes"]["test"]["scenario_groups"], 37)

    def test_detects_normalized_cross_split_leakage(self):
        prior = self.rows[0]
        leaked = Ticket("heldout", "test", prior.label, "heldout", "in_scope", prior.text.upper() + "?!")
        with self.assertRaisesRegex(ValueError, "cross-split duplicate"):
            benchmark.validate_splits([*self.rows, leaked])

    def test_inspection_matches_benchmark_selection(self):
        inspection = benchmark.classify(self.rows, "Please resend the shipping sticker.")
        self.assertEqual(inspection["policy_selected_by_validation"], self.report["policy_selected_by_validation"])
        self.assertEqual(inspection["decisions"]["word_gated"]["gate"], self.report["word_gated"]["gate"])

    def test_out_of_vocabulary_message_can_abstain(self):
        score = benchmark.Score("first", 0, 0)
        self.assertEqual(benchmark.Gate(0, 0).decide(score), benchmark.REVIEW)

    def test_release_numbers_match_checked_in_report(self):
        expected = json.loads(Path(__file__).with_name("benchmark-results.json").read_text(encoding="utf-8"))
        self.assertEqual(self.report, expected)

    def test_operating_points_use_validation_capacity(self):
        points = self.report["hybrid_gated"]["operating_points"]
        self.assertEqual([point["validation_coverage_target"] for point in points],
                         [0.4, 0.55, 0.7, 0.85, 1.0])
        self.assertGreaterEqual(points[1]["validation"]["coverage"], 0.55)
        self.assertLess(points[1]["test"]["coverage"], 0.55)

    def test_emit_paired_heldout_decisions(self):
        report, decisions = benchmark.evaluate_run(self.rows, self.source)
        self.assertEqual(len(decisions), report["split_sizes"]["test"]["tickets"])
        self.assertEqual(len({row["case_id"] for row in decisions}), len(decisions))
        self.assertEqual(sum(row["expected"] == benchmark.REVIEW for row in decisions), 21)
        self.assertEqual(sum(row["candidate"] == benchmark.REVIEW for row in decisions), 31)

    def test_clinc_normalization_preserves_official_test_size(self):
        fixture = {
            "train": [["Doc export please", "export"], ["I need an invoice", "invoice"],
                      ["Duplicate!", "export"], ["Validation duplicate?", "export"]],
            "oos_train": [["First unsupported", "oos"]],
            "val": [["Request a new invoice", "invoice"], ["validation duplicate ", "export"]],
            "oos_val": [["Second unsupported", "oos"]],
            "test": [["DUPLICATE", "export"]],
            "oos_test": [["Third unsupported", "oos"]],
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "data_full.json"
            path.write_text(json.dumps(fixture), encoding="utf-8")
            rows, source = clinc_benchmark(path)
        parts = benchmark.validate_splits(rows)
        self.assertEqual(source["removed_normalized_overlap"]["train"], 2)
        self.assertEqual(len(parts["test"]), 2)
        self.assertIn(OOS, {row.label for row in parts["test"]})


if __name__ == "__main__":
    unittest.main()
