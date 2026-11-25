"""Store and explain settlement reconciliations at a specific ledger cutoff."""

import argparse
import csv
import hashlib
import io
import json
import re
import sqlite3
import tempfile
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from audit import COLUMNS, TOTALS_SQL, build_report, parse_event


BATCH_COLUMNS = COLUMNS + ("booked_at", "available_at")
REPORT_VERSION = 1
SCHEMA = """
CREATE TABLE IF NOT EXISTS audit_runs (
    run_id TEXT PRIMARY KEY,
    manifest TEXT NOT NULL,
    report TEXT
);
CREATE TABLE IF NOT EXISTS input_rows (
    run_id TEXT NOT NULL REFERENCES audit_runs (run_id),
    source TEXT NOT NULL CHECK (source IN ('orders', 'settlements')),
    input_line INTEGER NOT NULL,
    raw_json TEXT NOT NULL,
    event_id TEXT,
    order_id TEXT,
    currency TEXT,
    event_type TEXT,
    amount_minor INTEGER,
    booked_at TEXT,
    available_at TEXT,
    disposition TEXT NOT NULL,
    detail TEXT,
    PRIMARY KEY (run_id, source, input_line)
);
CREATE INDEX IF NOT EXISTS rows_by_order ON input_rows (run_id, order_id);
CREATE INDEX IF NOT EXISTS rows_by_event ON input_rows (run_id, source, event_id);
"""

CLASSIFY_CANDIDATES = """
WITH candidate AS (
    SELECT * FROM input_rows WHERE run_id = :run_id AND disposition = 'candidate'
), payloads AS (
    SELECT DISTINCT source, event_id, order_id, currency, event_type, amount_minor, booked_at
    FROM candidate
), versions AS (
    SELECT source, event_id, COUNT(*) AS payload_count FROM payloads GROUP BY source, event_id
), decisions AS (
    SELECT candidate.source, candidate.input_line,
           CASE
               WHEN versions.payload_count > 1 THEN 'conflicting_event_id'
               WHEN ROW_NUMBER() OVER (
                   PARTITION BY candidate.source, candidate.event_id ORDER BY candidate.input_line
               ) > 1 THEN 'duplicate_row'
               ELSE 'accepted'
           END AS decision
    FROM candidate JOIN versions USING (source, event_id)
)
UPDATE input_rows
SET disposition = decisions.decision,
    detail = CASE decisions.decision
        WHEN 'conflicting_event_id' THEN 'event excluded'
        WHEN 'duplicate_row' THEN 'exact repeat counted once'
    END
FROM decisions
WHERE input_rows.run_id = :run_id AND input_rows.source = decisions.source
      AND input_rows.input_line = decisions.input_line
"""

SELECT_EVENTS = """
SELECT source, event_id, order_id, currency, event_type, amount_minor
FROM input_rows WHERE run_id = ? AND disposition = 'accepted'
"""


def utc_timestamp(value):
    """Return a fixed-width UTC timestamp for SQLite lexicographic comparison."""
    if not isinstance(value, str) or not re.fullmatch(
        r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)", value
    ):
        raise ValueError("use an ISO 8601 timestamp with an explicit UTC offset")
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    try:
        normalised = datetime.fromisoformat(value).astimezone(timezone.utc)
    except (ValueError, OverflowError) as error:
        raise ValueError("use a valid timestamp representable in UTC") from error
    return normalised.isoformat(timespec="microseconds")


@dataclass(frozen=True)
class Window:
    start: str
    end: str
    as_of: str

    @classmethod
    def parse(cls, start, end, as_of):
        window = cls(*(utc_timestamp(value) for value in (start, end, as_of)))
        if window.start >= window.end:
            raise ValueError("window start must precede window end")
        return window


@contextmanager
def snapshot(path):
    """Hash and stage the same bytes, keeping large exports off the heap."""
    digest = hashlib.sha256()
    with tempfile.TemporaryFile(mode="w+b") as spool:
        with path.open("rb") as source:
            for block in iter(lambda: source.read(65536), b""):
                digest.update(block)
                spool.write(block)
        spool.seek(0)
        with io.TextIOWrapper(spool, encoding="utf-8-sig", newline="") as stream:
            yield digest.hexdigest(), stream


def stage_rows(stream, source, run_id, window):
    reader = csv.DictReader(stream, strict=True)
    if tuple(reader.fieldnames or ()) != BATCH_COLUMNS:
        raise ValueError(f"{source} export header must be {','.join(BATCH_COLUMNS)}")
    for row in reader:
        event_id = (row.get("event_id") or "").strip() or None
        order_id = (row.get("order_id") or "").strip() or None
        currency = event_type = amount = booked = available = detail = None
        disposition = "candidate"
        try:
            booked = utc_timestamp(row["booked_at"])
            available = utc_timestamp(row["available_at"])
            if available < booked:
                raise ValueError("available_at precedes booked_at")
            if not window.start <= booked < window.end:
                disposition = "outside_window"
            elif available > window.as_of:
                disposition = "after_cutoff"
            else:
                event = parse_event(row)
                currency, event_type, amount = event.currency, event.event_type, event.amount_minor
        except ValueError as error:
            disposition = "invalid_row"
            detail = str(error)
        yield (run_id, source, reader.line_num, json.dumps(row, ensure_ascii=True),
               event_id, order_id, currency, event_type, amount, booked, available, disposition, detail)


def run_report(db, run_id, manifest):
    issue_query = """
        SELECT source, input_line AS line, event_id, order_id, disposition AS code, detail
        FROM input_rows WHERE run_id = ?
          AND disposition IN ('duplicate_row', 'conflicting_event_id', 'invalid_row')
        ORDER BY source, input_line
    """
    issues = [dict(row) for row in db.execute(issue_query, (run_id,))]
    events = db.execute(f"SELECT source, event_id, order_id, currency FROM ({SELECT_EVENTS})", (run_id,))
    totals = db.execute(TOTALS_SQL.format(event_query=SELECT_EVENTS), (run_id,))
    report = build_report(totals, events, issues, check_lifetime_refunds=False)
    counts = db.execute("""
        SELECT source, disposition, COUNT(*) AS rows FROM input_rows WHERE run_id = ?
        GROUP BY source, disposition ORDER BY source, disposition
    """, (run_id,))
    report.update(run_id=run_id, manifest=manifest, input_selection=[dict(row) for row in counts])
    return report


def reconcile(db, orders, settlements, window):
    with snapshot(orders) as (orders_sha, orders_stream), snapshot(settlements) as (settlements_sha, settlements_stream):
        manifest = {
            "schema_version": REPORT_VERSION,
            "window": {"start": window.start, "end": window.end, "as_of": window.as_of},
            "source_sha256": {"orders": orders_sha, "settlements": settlements_sha},
        }
        identity = json.dumps(manifest, sort_keys=True, separators=(",", ":"))
        run_id = hashlib.sha256(identity.encode("utf-8")).hexdigest()
        with db:
            db.execute("BEGIN IMMEDIATE")
            stored = db.execute("SELECT report FROM audit_runs WHERE run_id = ?", (run_id,)).fetchone()
            if stored:
                return json.loads(stored["report"])
            db.execute("INSERT INTO audit_runs (run_id, manifest) VALUES (?, ?)", (run_id, identity))
            for source, stream in (("orders", orders_stream), ("settlements", settlements_stream)):
                db.executemany(
                    "INSERT INTO input_rows VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    stage_rows(stream, source, run_id, window),
                )
            db.execute(CLASSIFY_CANDIDATES, {"run_id": run_id})
            report = run_report(db, run_id, manifest)
            db.execute("UPDATE audit_runs SET report = ? WHERE run_id = ?", (json.dumps(report), run_id))
            return report


def explain(db, run_id, order_id):
    stored = db.execute("SELECT report FROM audit_runs WHERE run_id = ?", (run_id,)).fetchone()
    if stored is None:
        raise ValueError("unknown run ID")
    report = json.loads(stored["report"])
    rows = db.execute("""
        SELECT source, input_line, disposition, detail, raw_json FROM input_rows
        WHERE run_id = ? AND order_id = ? AND disposition NOT IN ('after_cutoff', 'outside_window')
        ORDER BY source, input_line
    """, (run_id, order_id))
    lineage = []
    for row in rows:
        item = dict(row)
        item["fields"] = json.loads(item.pop("raw_json"))
        lineage.append(item)
    if not lineage:
        raise ValueError("no visible source rows for this order")
    return {
        "run_id": run_id, "order_id": order_id, "manifest": report["manifest"],
        "records": [record for record in report["records"] if record["order_id"] == order_id],
        "source_rows": lineage,
    }


def connect(path):
    db = sqlite3.connect(path, timeout=30)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript(SCHEMA)
    except sqlite3.Error:
        db.close()
        raise
    return db


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, type=Path, help="SQLite storage for run data and source rows")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run")
    run.add_argument("orders", type=Path)
    run.add_argument("settlements", type=Path)
    run.add_argument("--start", required=True)
    run.add_argument("--end", required=True)
    run.add_argument("--as-of", required=True)
    run.add_argument("--fail-on-findings", action="store_true")
    trace = commands.add_parser("explain")
    trace.add_argument("run_id")
    trace.add_argument("order_id")
    args = parser.parse_args()
    try:
        if args.command == "run":
            for source in (args.orders, args.settlements):
                if args.db.exists() and args.db.samefile(source):
                    raise ValueError("database path points to an input export")
            window = Window.parse(args.start, args.end, args.as_of)
            with closing(connect(args.db)) as db:
                result = reconcile(db, args.orders, args.settlements, window)
        else:
            if not args.db.is_file():
                raise ValueError("run database does not exist")
            with closing(connect(args.db)) as db:
                result = explain(db, args.run_id, args.order_id)
    except (OSError, ValueError, csv.Error, sqlite3.Error) as error:
        parser.exit(2, f"batch_audit: {error}\n")
    print(json.dumps(result, indent=2))
    if args.command == "run" and args.fail_on_findings and (result["summary"]["review"] or result["input_issues"]):
        parser.exit(1)


if __name__ == "__main__":
    main()
