"""Rebuild a market-segmented funnel at an event-data cutoff."""

import argparse
from collections import Counter, defaultdict
from contextlib import closing
import csv
from datetime import datetime, timedelta, timezone
from fractions import Fraction
import json
from pathlib import Path
import re
import sqlite3


FIELDS = ("event_id", "unit_id", "kind", "occurred_at", "available_at", "variant", "market")
KINDS = frozenset(("exposure", "activation", "conversion"))
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
SCHEMA = """
CREATE TABLE input (
    event_id TEXT NOT NULL, unit_id TEXT NOT NULL, kind TEXT NOT NULL,
    occurred INTEGER NOT NULL, available INTEGER NOT NULL,
    variant TEXT NOT NULL, market TEXT NOT NULL
);
"""
SEQUENCE = """
WITH ranked_exposures AS (
    SELECT *, ROW_NUMBER() OVER (PARTITION BY unit_id ORDER BY occurred, event_id) AS ordinal
    FROM events WHERE kind = 'exposure'
), cohort AS (
    SELECT *, occurred + :duration AS deadline FROM ranked_exposures
    WHERE ordinal = 1 AND occurred >= :start AND occurred < :end
), stages AS (
    SELECT exposure.unit_id, exposure.event_id AS exposure_id, exposure.occurred AS exposure_time,
           exposure.variant, exposure.market, exposure.deadline,
           (
               SELECT activation.event_id FROM events AS activation
               WHERE activation.unit_id = exposure.unit_id AND activation.kind = 'activation'
                 AND activation.occurred > exposure.occurred AND activation.occurred <= exposure.deadline
               ORDER BY activation.occurred, activation.event_id LIMIT 1
           ) AS activation_id,
           EXISTS (
               SELECT 1 FROM events AS repeat
               WHERE repeat.unit_id = exposure.unit_id AND repeat.kind = 'exposure'
                 AND repeat.variant <> exposure.variant
                 AND repeat.occurred BETWEEN exposure.occurred AND exposure.deadline
           ) AS crossover
    FROM cohort AS exposure
), converted AS (
    SELECT stages.*, activation.occurred AS activation_time,
           (
               SELECT conversion.event_id FROM events AS conversion
               WHERE conversion.unit_id = stages.unit_id AND conversion.kind = 'conversion'
                 AND conversion.occurred > activation.occurred AND conversion.occurred <= stages.deadline
               ORDER BY conversion.occurred, conversion.event_id LIMIT 1
           ) AS conversion_id
    FROM stages LEFT JOIN events AS activation ON activation.event_id = stages.activation_id
)
SELECT converted.*, conversion.occurred AS conversion_time
FROM converted LEFT JOIN events AS conversion ON conversion.event_id = converted.conversion_id
ORDER BY converted.unit_id
"""


def timestamp(text):
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:Z|[+-](?:0[0-9]|1[0-9]|2[0-3]):[0-5][0-9])", text):
        raise ValueError("use a timestamp with seconds and an explicit offset")
    value = datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(timezone.utc) - EPOCH
    return value.days * 86400 + value.seconds


def read_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        if tuple(reader.fieldnames or ()) != FIELDS:
            raise ValueError("expected columns " + ", ".join(FIELDS))
        for row in reader:
            try:
                if None in row or any(row[field] is None for field in FIELDS):
                    raise ValueError("wrong number of columns")
                event_id, unit, kind, occurred, available, variant, market = (
                    row[field].strip() for field in FIELDS
                )
                if not event_id or not unit or kind not in KINDS:
                    raise ValueError("event_id, unit_id and a valid kind are required")
                if (kind == "exposure" and not (variant and market)) or (
                    kind != "exposure" and (variant or market)
                ):
                    raise ValueError("variant and market belong on exposure records")
                occurred, available = timestamp(occurred), timestamp(available)
                if occurred > available:
                    raise ValueError("available_at precedes occurred_at")
            except (ValueError, OverflowError) as error:
                raise ValueError(f"line {reader.line_num}: {error}") from error
            yield event_id, unit, kind, occurred, available, variant, market


def canonicalize(db, cutoff):
    db.execute("""
        CREATE TEMP TABLE versions AS
        SELECT event_id, unit_id, kind, occurred, variant, market, COUNT(*) AS copies
        FROM input WHERE available <= ?
        GROUP BY event_id, unit_id, kind, occurred, variant, market
    """, (cutoff,))
    db.execute("""
        CREATE TEMP TABLE ids AS SELECT event_id, COUNT(*) AS versions
        FROM versions GROUP BY event_id
    """)
    db.execute("CREATE UNIQUE INDEX ids_by_event ON ids (event_id)")
    db.execute("""
        CREATE TEMP TABLE events AS
        SELECT versions.* FROM versions JOIN ids USING (event_id) WHERE ids.versions = 1
    """)
    db.execute("CREATE UNIQUE INDEX accepted_by_id ON events (event_id)")
    db.execute("CREATE INDEX event_sequence ON events (unit_id, kind, occurred, event_id)")
    return {
        "input_rows": db.execute("SELECT COUNT(*) FROM input").fetchone()[0],
        "unavailable_rows": db.execute("SELECT COUNT(*) FROM input WHERE available > ?", (cutoff,)).fetchone()[0],
        "conflicting_ids": db.execute("SELECT COUNT(*) FROM ids WHERE versions > 1").fetchone()[0],
        "repeat_rows_collapsed": db.execute("SELECT COALESCE(SUM(copies - 1), 0) FROM events").fetchone()[0],
    }


def count_stages(rows):
    exposed = len(rows)
    activated = sum(row["activation_time"] is not None for row in rows)
    converted = sum(row["conversion_time"] is not None for row in rows)
    return {"exposed": exposed, "activated": activated, "converted": converted,
            "activation_pct": round(100 * activated / exposed, 2),
            "conversion_pct": round(100 * converted / exposed, 2),
            "conversion_from_activation_pct": round(100 * converted / activated, 2) if activated else None}


def standardized_rate(segments, weights):
    if weights.keys() != segments.keys():
        return None
    pooled_total = sum(weights.values())
    weighted = sum(Fraction(segments[market]["converted"] * total,
                            segments[market]["exposed"] * pooled_total)
                   for market, total in weights.items())
    return round(float(weighted * 100), 2)


def analyze(path, start, end, as_of, hours=24, audit_unit=None):
    start_time, end_time, cutoff = map(timestamp, (start, end, as_of))
    if start_time >= end_time or hours < 1:
        raise ValueError("start must precede end and attribution hours must be positive")
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        db.executescript(SCHEMA)
        db.executemany("INSERT INTO input VALUES (?, ?, ?, ?, ?, ?, ?)", read_rows(path))
        data = canonicalize(db, cutoff)
        cohort = list(db.execute(SEQUENCE, {"start": start_time, "end": end_time, "duration": hours * 3600}))

    mature = [row for row in cohort if row["deadline"] <= cutoff]
    data.update(eligible_units=len(cohort), immature_units=len(cohort) - len(mature),
                crossover_units=sum(row["crossover"] for row in mature))
    grouped = defaultdict(list)
    for row in mature:
        grouped[row["variant"]].append(row)
    market_weights = Counter(row["market"] for row in mature)
    variants = {}
    for variant, rows in sorted(grouped.items()):
        by_market = defaultdict(list)
        for row in rows:
            by_market[row["market"]].append(row)
        segments = {market: count_stages(members) for market, members in sorted(by_market.items())}
        variants[variant] = {**count_stages(rows), "markets": segments,
                             "standardized_conversion_pct": standardized_rate(segments, market_weights)}
    report = {
        "window": {"start": start, "end": end, "as_of": as_of, "attribution_hours": hours},
        "data_quality": data,
        "standardization_exposures_by_market": dict(sorted(market_weights.items())),
        "variants": variants,
    }
    if audit_unit is not None:
        trace = next((dict(row) for row in cohort if row["unit_id"] == audit_unit), None)
        if trace is not None:
            trace["mature"] = trace["deadline"] <= cutoff
            trace["crossover"] = bool(trace["crossover"])
            for field in ("exposure_time", "deadline", "activation_time", "conversion_time"):
                if trace[field] is not None:
                    trace[field] = (EPOCH + timedelta(seconds=trace[field])).isoformat().replace("+00:00", "Z")
        report["unit_trace"] = trace
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("events", type=Path)
    parser.add_argument("--start", required=True)
    parser.add_argument("--end", required=True)
    parser.add_argument("--as-of", required=True)
    parser.add_argument("--hours", type=int, default=24)
    parser.add_argument("--unit", help="include one unit's assignment and selected events")
    args = parser.parse_args()
    try:
        result = analyze(args.events, args.start, args.end, args.as_of, args.hours, args.unit)
    except (OSError, csv.Error, ValueError, OverflowError, sqlite3.Error) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
