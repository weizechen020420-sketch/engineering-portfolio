"""Keep local routing release reviews in a browsable SQLite history."""

import argparse
from contextlib import closing
import csv
from datetime import datetime, timezone
from hashlib import sha256
from html import escape
import json
from pathlib import Path
import re
import sqlite3
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs
from wsgiref.simple_server import make_server

from release_review import Policy, gate_report, html_report, read_cases


MAX_BODY = 256 * 1024
MAX_CASES = 1000
DETAIL = re.compile(r"/(api/)?reviews/([a-f0-9]{64})")
JSON = "application/json; charset=utf-8"
HTML = "text/html; charset=utf-8"


def home(entries, error=""):
    items = "".join(
        f'<li><a href="/reviews/{escape(entry["id"])}">{escape(entry["decision"].upper())} · {entry["cases"]} cases</a> '
        f'<time>{escape(entry["created_at"])}</time></li>'
        for entry in entries
    )
    notice = f'<p role="alert">{escape(error)}</p>' if error else ""
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Release review</title>
<style>
body{{margin:36px auto;padding:0 18px;max-width:740px;color:#192322;background:#f3f4f2;font:16px/1.5 system-ui}}
textarea{{display:block;box-sizing:border-box;width:100%;min-height:140px;margin:8px 0;padding:10px}}
button{{padding:8px 14px}} li{{padding:6px 0}} time{{color:#4b5956}}
</style></head><body><main><h1>Release review</h1>
{notice}<form action="/reviews" method="post"><label for="csv">Paste paired decisions CSV</label>
<textarea id="csv" name="csv" spellcheck="false" required placeholder="case_id,slice,group,expected,baseline,candidate"></textarea>
<button>Review decisions</button></form>
<h2>Recent reviews</h2><ul>{items or "<li>No reviews yet.</li>"}</ul></main></body></html>"""


def parse_review(environ, form, length):
    raw = environ["wsgi.input"].read(length)
    if len(raw) != length:
        raise ValueError("incomplete request body")
    if form:
        fields = parse_qs(raw.decode("utf-8"), errors="strict", strict_parsing=True, max_num_fields=1)
        raw = fields.get("csv", [""])[0].encode("utf-8")
    with TemporaryDirectory() as directory:
        path = Path(directory) / "decisions.csv"
        path.write_bytes(raw)
        cases = read_cases(path)
    if len(cases) > MAX_CASES:
        raise ValueError(f"one review can contain up to {MAX_CASES} cases")
    payload = json.dumps(gate_report(cases, Policy()), sort_keys=True)
    # The review ID covers decisions as well as the cohort.
    fingerprint = json.dumps([payload, [(case.baseline, case.candidate) for case in cases]])
    return sha256(fingerprint.encode("utf-8")).hexdigest(), payload


def create_app(database):
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute(
            "CREATE TABLE IF NOT EXISTS reviews (id TEXT PRIMARY KEY, created_at TEXT NOT NULL, "
            "report TEXT NOT NULL)"
        )

    def lookup(connection, key):
        row = connection.execute("SELECT id, created_at, report FROM reviews WHERE id = ?", (key,)).fetchone()
        return {"id": row[0], "created_at": row[1], "report": json.loads(row[2])} if row else None

    def recent(connection):
        rows = connection.execute(
            "SELECT id, created_at, report FROM reviews ORDER BY created_at DESC, id DESC LIMIT 20"
        )
        entries = []
        for key, when, content in rows:
            report = json.loads(content)
            entries.append({
                "id": key, "created_at": when, "decision": report["decision"], "cases": report["cases"],
            })
        return entries

    def app(environ, start_response):
        def respond(status, body, content_type=HTML, headers=()):
            encoded = (json.dumps(body) if content_type == JSON else body).encode("utf-8")
            start_response(status, [
                ("Content-Type", content_type), ("Content-Length", str(len(encoded))),
                ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"), *headers,
            ])
            return [encoded]

        method, path = environ["REQUEST_METHOD"], environ["PATH_INFO"]
        detail = DETAIL.fullmatch(path)
        with closing(sqlite3.connect(database)) as connection, connection:
            if method == "GET" and path in ("/", "/api/reviews"):
                items = recent(connection)
                return respond("200 OK", items, JSON) if path.startswith("/api/") else respond("200 OK", home(items))
            if method == "GET" and detail:
                entry = lookup(connection, detail[2])
                if not entry:
                    return respond("404 Not Found", {"error": "review not found"}, JSON)
                if detail[1]:
                    return respond("200 OK", entry, JSON)
                nav = f'<nav><a href="/">Review history</a> · <a href="/api/reviews/{detail[2]}">JSON</a></nav>'
                page = html_report(entry["report"]).replace("<body><main>", "<body><main>" + nav, 1)
                return respond("200 OK", page)
            if method == "POST" and path in ("/reviews", "/api/reviews"):
                form = path == "/reviews"
                origin = environ.get("HTTP_ORIGIN")
                own_origin = environ["wsgi.url_scheme"] + "://" + environ.get("HTTP_HOST", "")
                if origin and origin != own_origin:
                    return respond("403 Forbidden", {"error": "open the review form on this server"}, JSON)
                content_type = environ.get("CONTENT_TYPE", "").partition(";")[0].strip().lower()
                required = "application/x-www-form-urlencoded" if form else "text/csv"
                if content_type != required:
                    return respond("415 Unsupported Media Type", {"error": f"send {required}"}, JSON)
                try:
                    length = int(environ.get("CONTENT_LENGTH") or 0)
                    if length > MAX_BODY:
                        return respond("413 Payload Too Large", {"error": f"body limit is {MAX_BODY} bytes"}, JSON)
                    if length <= 0:
                        raise ValueError("the request needs a nonempty CSV body")
                    key, payload = parse_review(environ, form, length)
                except (ValueError, csv.Error) as error:
                    if form:
                        return respond("400 Bad Request", home(recent(connection), str(error)))
                    return respond("400 Bad Request", {"error": str(error)}, JSON)
                inserted = connection.execute(
                    "INSERT OR IGNORE INTO reviews VALUES (?, ?, ?)",
                    (key, datetime.now(timezone.utc).isoformat(), payload),
                ).rowcount
                location = f"/reviews/{key}"
                if form:
                    return respond("303 See Other", "", headers=(("Location", location),))
                return respond("201 Created" if inserted else "200 OK", lookup(connection, key), JSON,
                               (("Location", "/api" + location),))
            return respond("404 Not Found", {"error": "route not found"}, JSON)

    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=Path("reviews.sqlite3"))
    parser.add_argument("--port", type=int, default=8027)
    args = parser.parse_args()
    with make_server("127.0.0.1", args.port, create_app(args.database)) as server:
        print(f"http://127.0.0.1:{server.server_port}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
