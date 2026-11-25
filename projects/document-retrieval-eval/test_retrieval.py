import json
from pathlib import Path
import unittest

from retrieval import CALIBRATION, HELD_OUT, evaluate, inspect, lexical, topics, visible_passages


class RetrievalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = evaluate()

    def test_bilingual_tokens_and_concepts(self):
        self.assertIn("发票", lexical("请下载电子发票"))
        self.assertIn("pdf", lexical("Print the PDF"))
        self.assertEqual(topics("I need a tax receipt"), topics("我需要一份发票"))

    def test_version_boundary_changes_the_citation(self):
        past = visible_passages("2026-05-31", "public")
        current = visible_passages("2026-06-01", "public")
        self.assertIn("return-label/v1/download", {passage.citation for passage in past})
        replacement = {passage.citation for passage in current if passage.document == "return-label"}
        self.assertEqual(replacement, {"return-label/v2/download", "return-label/v2/drop-off"})

    def test_audience_tightening_has_no_public_fallback(self):
        staff = {passage.citation for passage in visible_passages("2026-08-01", "staff")}
        public = {passage.citation for passage in visible_passages("2026-08-01", "public")}
        self.assertIn("export/v2/download", staff)
        self.assertNotIn("export/v2/download", public)
        self.assertNotIn("export/v1/download", public)

    def test_single_query_returns_original_paragraph(self):
        answer = inspect("Can I have a copy of the tax receipt?", "2026-11-20", "public")
        self.assertEqual(answer["status"], "cited")
        self.assertEqual(answer["evidence"]["citation"], "invoice/v1/copy")
        self.assertIn("补开发票", answer["evidence"]["text"])

    def test_public_export_and_unrelated_request_need_review(self):
        for query in ("Where can I download order CSV?", "What is the time of the next eclipse?"):
            with self.subTest(query=query):
                answer = inspect(query, "2026-11-20", "public")
                self.assertEqual((answer["status"], answer["evidence"]), ("review", None))

    def test_report_paths_stay_within_eligible_revisions(self):
        questions = {question.id: question for question in HELD_OUT}
        for result in self.report["methods"].values():
            for row in result["decisions"]:
                question = questions[row["id"]]
                eligible = {p.citation for p in visible_passages(question.date, question.role)}
                self.assertTrue(set(row["top3"]) <= eligible)
                if row["citation"] is not None:
                    self.assertIn(row["citation"], eligible)

    def test_held_out_questions_are_distinct_from_calibration(self):
        def normalize(question):
            return "".join(lexical(question.text))

        self.assertTrue(set(map(normalize, HELD_OUT)).isdisjoint(map(normalize, CALIBRATION)))

    def test_frozen_report(self):
        expected = json.loads(Path(__file__).with_name("results.json").read_text(encoding="utf-8"))
        self.assertEqual(self.report, expected)


if __name__ == "__main__":
    unittest.main()
