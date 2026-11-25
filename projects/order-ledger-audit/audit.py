"""Reconcile an order ledger against a separate settlement export."""

import argparse
import csv
import json
import re
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path


COLUMNS = ("event_id", "order_id", "currency", "event_type", "amount_minor")

TOTALS_SQL = """
WITH events AS ({event_query}), totals AS (
    SELECT order_id, currency,
           SUM(CASE WHEN source = 'orders' AND event_type = 'capture'
                    THEN amount_minor ELSE 0 END) AS expected_captured,
           SUM(CASE WHEN source = 'settlements' AND event_type = 'capture'
                    THEN amount_minor ELSE 0 END) AS observed_captured,
           SUM(CASE WHEN source = 'orders' AND event_type = 'refund'
                    THEN -amount_minor ELSE 0 END) AS expected_refunded,
           SUM(CASE WHEN source = 'settlements' AND event_type = 'refund'
                    THEN -amount_minor ELSE 0 END) AS observed_refunded
    FROM events
    GROUP BY order_id, currency
)
SELECT * FROM totals ORDER BY order_id, currency
"""


@dataclass(frozen=True)
class Event:
    event_id: str
    order_id: str
    currency: str
    event_type: str
    amount_minor: int


def parse_event(row):
    if None in row or any(row[column] is None for column in COLUMNS):
        raise ValueError("wrong column count")
    event_id, order_id, currency, event_type, raw_amount = (
        row[column].strip() for column in COLUMNS
    )
    if not event_id or not order_id:
        raise ValueError("event_id and order_id are required")
    if not re.fullmatch(r"[A-Z]{3}", currency):
        raise ValueError("currency must contain three uppercase letters")
    if event_type not in ("capture", "refund"):
        raise ValueError("event_type must be capture or refund")
    if not re.fullmatch(r"-?[0-9]{1,12}", raw_amount):
        raise ValueError("amount_minor must be an integer of up to 12 digits")
    amount = int(raw_amount)
    if (event_type == "capture" and amount <= 0) or (
        event_type == "refund" and amount >= 0
    ):
        raise ValueError("captures must be positive and refunds negative")
    return Event(event_id, order_id, currency, event_type, amount)


def read_export(path, source):
    """Accept the first exact event and isolate every version of a conflicting ID."""
    events_by_id = defaultdict(list)
    issues = []
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.DictReader(stream, strict=True)
        if rows.fieldnames is None or tuple(rows.fieldnames) != COLUMNS:
            raise ValueError(f"{source} export header must be {','.join(COLUMNS)}")
        for raw in rows:
            line = rows.line_num
            try:
                event = parse_event(raw)
            except ValueError as error:
                issues.append({
                    "source": source,
                    "line": line,
                    "event_id": raw.get("event_id"),
                    "order_id": raw.get("order_id"),
                    "code": "invalid_row",
                    "detail": str(error),
                })
                continue
            events_by_id[event.event_id].append((line, event))

    accepted = []
    for event_id, entries in events_by_id.items():
        first = entries[0][1]
        conflicting = any(event != first for _, event in entries)
        if not conflicting:
            accepted.append(first)
        for line, event in entries if conflicting else entries[1:]:
            issues.append({
                "source": source,
                "line": line,
                "event_id": event_id,
                "order_id": event.order_id,
                "code": "conflicting_event_id" if conflicting else "duplicate_row",
                "detail": "event excluded" if conflicting else "exact repeat counted once",
            })
    return accepted, issues


def compare(orders_path, settlements_path):
    expected, order_issues = read_export(orders_path, "orders")
    observed, settlement_issues = read_export(settlements_path, "settlements")
    issues = sorted(order_issues + settlement_issues, key=lambda i: (i["source"], i["line"]))
    indexed_events = []
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        db.execute("""
            CREATE TABLE staged_events (
                source TEXT, event_id TEXT, order_id TEXT, currency TEXT,
                event_type TEXT, amount_minor INTEGER,
                PRIMARY KEY (source, event_id)
            )
        """)
        for source, events in (("orders", expected), ("settlements", observed)):
            db.executemany(
                "INSERT INTO staged_events VALUES (?, ?, ?, ?, ?, ?)",
                [(source, e.event_id, e.order_id, e.currency, e.event_type, e.amount_minor)
                 for e in events],
            )
            for event in events:
                indexed_events.append((source, event.event_id, event.order_id, event.currency))
        rows = db.execute(TOTALS_SQL.format(event_query="SELECT * FROM staged_events"))
        return build_report(rows, indexed_events, issues)


def build_report(rows, indexed_events, issues, *, check_lifetime_refunds=True):
    incomplete = {
        issue["order_id"].strip()
        for issue in issues
        if issue["code"] != "duplicate_row" and issue["order_id"]
    }
    references = defaultdict(lambda: {"orders": [], "settlements": []})
    currencies = defaultdict(lambda: {"orders": set(), "settlements": set()})
    for source, event_id, order_id, currency in indexed_events:
        references[order_id, currency][source].append(event_id)
        currencies[order_id][source].add(currency)

    records = []
    for values in rows:
        row = dict(values)
        order_id, currency = row["order_id"], row["currency"]
        event_ids = references[order_id, currency]
        flags = []
        order_currencies = currencies[order_id]
        if all(order_currencies.values()) and (
            order_currencies["orders"] != order_currencies["settlements"]
        ):
            flags.append("currency_mismatch")
        if order_id in incomplete:
            flags.append("source_row_excluded")

        capture_delta = row["observed_captured"] - row["expected_captured"]
        refund_delta = row["observed_refunded"] - row["expected_refunded"]
        if not event_ids["orders"]:
            flags.append("unexpected_settlement")
        elif not event_ids["settlements"]:
            flags.append("missing_settlement")
        if capture_delta:
            flags.append("capture_total_differs")
        if refund_delta:
            flags.append("refund_total_differs")
        if check_lifetime_refunds and row["expected_refunded"] > row["expected_captured"]:
            flags.append("orders_refund_exceeds_capture")
        if check_lifetime_refunds and row["observed_refunded"] > row["observed_captured"]:
            flags.append("settlements_refund_exceeds_capture")

        row.update(
            status="review" if flags else "matched",
            reasons=flags,
            capture_delta_minor=capture_delta,
            refund_delta_minor=refund_delta,
            source_event_ids={key: sorted(ids) for key, ids in event_ids.items()},
        )
        records.append(row)

    summary = Counter(row["status"] for row in records)
    return {
        "summary": {
            "order_currency_pairs": len(records),
            "matched": summary["matched"],
            "review": summary["review"],
            "input_issues": dict(sorted(Counter(issue["code"] for issue in issues).items())),
        },
        "records": records,
        "input_issues": issues,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("orders", type=Path)
    parser.add_argument("settlements", type=Path)
    parser.add_argument("--output", type=Path, help="Write JSON to this path")
    parser.add_argument("--fail-on-findings", action="store_true",
                        help="Exit 1 when any review record or input issue is present")
    args = parser.parse_args()
    try:
        if args.output and args.output.exists() and any(
            args.output.samefile(source) for source in (args.orders, args.settlements)
        ):
            raise ValueError("output path points to an input export")
        report = compare(args.orders, args.settlements)
        data = json.dumps(report, indent=2) + "\n"
        if args.output:
            args.output.write_text(data, encoding="utf-8")
        else:
            print(data, end="")
    except (OSError, ValueError, csv.Error, sqlite3.Error) as error:
        parser.exit(2, f"audit: {error}\n")
    if args.fail_on_findings and (report["summary"]["review"] or report["input_issues"]):
        parser.exit(1)


if __name__ == "__main__":
    main()
