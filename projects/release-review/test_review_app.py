from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from urllib.parse import urlencode
from wsgiref.util import setup_testing_defaults
from wsgiref.validate import validator

from review_app import MAX_BODY, create_app


HEADER = b"case_id,slice,group,expected,baseline,candidate\n"
SAMPLE = Path(__file__).resolve().parents[1] / "support-routing-eval" / "decisions.csv"


class ReviewAppTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.db = Path(temporary.name) / "reviews.sqlite3"
        self.app = validator(create_app(self.db))

    def request(self, path, method="GET", body=b"", mime="text/csv", **extra):
        environ = {}
        setup_testing_defaults(environ)
        environ.update(
            PATH_INFO=path, QUERY_STRING="", REQUEST_METHOD=method, CONTENT_TYPE=mime,
            CONTENT_LENGTH=str(len(body)), **{"wsgi.input": BytesIO(body)},
        )
        environ.update(extra)
        metadata = []
        response = self.app(environ, lambda status, headers, *_: metadata.extend((status, dict(headers))))
        try:
            payload = b"".join(response).decode("utf-8")
        finally:
            response.close()
        self.assertEqual(int(metadata[1]["Content-Length"]), len(payload.encode("utf-8")))
        return metadata[0], metadata[1], payload

    def test_post_get_list_and_repeat_after_restart(self):
        body = SAMPLE.read_bytes()
        status, headers, content = self.request("/api/reviews", "POST", body)
        created = json.loads(content)
        self.assertEqual(status, "201 Created")
        self.assertEqual(created["report"]["decision"], "hold")
        self.assertEqual(created["report"]["cases"], 68)
        self.app = validator(create_app(self.db))
        self.assertEqual(json.loads(self.request(headers["Location"])[2]), created)
        status, _, content = self.request("/api/reviews", "POST", body)
        self.assertEqual(status, "200 OK")
        self.assertEqual(json.loads(content), created)
        listed = json.loads(self.request("/api/reviews")[2])
        self.assertEqual(len(listed), 1)
        self.assertEqual(listed[0]["id"], created["id"])

    def test_html_form_shows_report_with_escaped_case_id(self):
        fixture = HEADER + b"<sample>,shipping,s1,correct,correct,wrong\n"
        payload = urlencode({"csv": fixture.decode("utf-8")}).encode("utf-8")
        status, headers, _ = self.request("/reviews", "POST", payload, "application/x-www-form-urlencoded")
        self.assertEqual(status, "303 See Other")
        page = self.request(headers["Location"])[2]
        self.assertIn("&lt;sample&gt;", page)
        self.assertNotIn("<sample>", page)
        self.assertIn("Review history", page)
        self.assertIn(headers["Location"], self.request("/")[2])

    def test_distinct_decisions_can_share_a_cohort(self):
        first = HEADER + b"case,shipping,s1,correct,wrong_a,correct\n"
        second = first.replace(b"wrong_a", b"wrong_b")
        before = json.loads(self.request("/api/reviews", "POST", first)[2])
        after = json.loads(self.request("/api/reviews", "POST", second)[2])
        self.assertEqual(before["report"]["cohort_sha256"], after["report"]["cohort_sha256"])
        self.assertNotEqual(before["id"], after["id"])

    def test_bad_input_does_not_create_history_entry(self):
        status, _, _ = self.request("/api/reviews", "POST", b"bad,header\n")
        self.assertEqual(status, "400 Bad Request")
        status, _, _ = self.request("/api/reviews", "POST", HEADER, CONTENT_LENGTH=str(MAX_BODY + 1))
        self.assertEqual(status, "413 Payload Too Large")
        status, _, _ = self.request("/api/reviews", "POST", HEADER, CONTENT_LENGTH=str(len(HEADER) + 1))
        self.assertEqual(status, "400 Bad Request")
        status, _, _ = self.request("/api/reviews", "POST", HEADER, mime="application/json")
        self.assertEqual(status, "415 Unsupported Media Type")
        self.assertEqual(self.request("/api/reviews")[2], "[]")
        self.assertEqual(self.request("/api/reviews/" + "f" * 64)[0], "404 Not Found")

    def test_form_rejects_another_origin(self):
        status, _, _ = self.request(
            "/reviews", "POST", b"csv=anything", "application/x-www-form-urlencoded",
            HTTP_HOST="localhost:8027", HTTP_ORIGIN="https://another.example",
        )
        self.assertEqual(status, "403 Forbidden")
        self.assertEqual(self.request("/api/reviews")[2], "[]")


if __name__ == "__main__":
    unittest.main()
