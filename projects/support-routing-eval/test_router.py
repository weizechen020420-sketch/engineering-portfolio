import csv
from pathlib import Path
import tempfile
import unittest

from router import (
    Decision, EXAMPLES, REVIEW, evaluate, first_match, load_tickets, measure,
    predictions, rank_queues, selective,
)


class RoutingTests(unittest.TestCase):
    def test_specific_phrase_subsumes_its_generic_word(self):
        score, queue, evidence = rank_queues("Please send a return label.")[0]
        self.assertEqual((score, queue, evidence), (4, "returns", ("return label",)))

    def test_word_boundaries(self):
        self.assertEqual(first_match("Happy to see the new showcase."), Decision(REVIEW, ()))

    def test_threshold_supports_handoff_on_overlapping_cues(self):
        self.assertEqual(selective("Invoice and tracking are missing.", 1, 2).queue, REVIEW)

    def test_audit_finds_nonexistent_citation(self):
        ticket = {"id": "test", "queue": "account", "slice": "direct", "text": "Forgot password"}
        records = predictions([ticket], lambda _: Decision("account", ("invoice",)))
        self.assertEqual(measure(records)["unsupported_evidence"], 1)

    def test_handoff_avoids_misroute_cost_but_increases_manual_work(self):
        report = evaluate(EXAMPLES)
        select = report["selective"]["overall"]
        base = report["first_match"]["overall"]
        self.assertLess(select["wrong_auto_routes"], base["wrong_auto_routes"])
        self.assertGreater(select["manual_reviews"], base["manual_reviews"])
        self.assertEqual(select["unsupported_evidence"], 0)

    def test_exact_duplicates_cannot_cross_splits(self):
        rows = [
            ["V1", "validation", "direct", "billing", "An invoice"],
            ["T1", "test", "direct", "billing", "An INVOICE!"],
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "tickets.csv"
            with path.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.writer(handle)
                writer.writerow(["id", "split", "slice", "queue", "text"])
                writer.writerows(rows)
            with self.assertRaisesRegex(ValueError, "repeated ticket"):
                load_tickets(path)


if __name__ == "__main__":
    unittest.main()
