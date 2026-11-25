"""A transactional shipment-event inbox with a rebuildable status projection."""

import argparse
from contextlib import contextmanager
from dataclasses import dataclass
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import uuid


MAX_ATTEMPTS = 3
STATUSES = frozenset({
    "InfoReceived", "InTransit", "OutForDelivery", "AvailableForPickup",
    "Delivered", "AttemptFail", "Expired", "Exception", "Pending",
})
SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    event_id TEXT PRIMARY KEY,
    shipment_id TEXT NOT NULL,
    occurred_at INTEGER NOT NULL,
    status TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'pending' CHECK (state IN ('pending', 'processed', 'dead')),
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error TEXT
);
CREATE INDEX IF NOT EXISTS events_state ON events(state);
CREATE TABLE IF NOT EXISTS shipments (
    shipment_id TEXT PRIMARY KEY,
    occurred_at INTEGER NOT NULL,
    event_id TEXT NOT NULL REFERENCES events(event_id),
    status TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS attempt_log (
    sequence INTEGER PRIMARY KEY,
    event_id TEXT NOT NULL REFERENCES events(event_id),
    attempt INTEGER NOT NULL,
    outcome TEXT NOT NULL,
    error TEXT
);
CREATE INDEX IF NOT EXISTS attempt_log_event ON attempt_log(event_id);
"""
UPSERT_SHIPMENT = """
INSERT INTO shipments (shipment_id, occurred_at, event_id, status)
VALUES (?, ?, ?, ?)
ON CONFLICT(shipment_id) DO UPDATE SET
    occurred_at = excluded.occurred_at,
    event_id = excluded.event_id,
    status = excluded.status
WHERE (excluded.occurred_at, excluded.event_id) > (shipments.occurred_at, shipments.event_id)
"""


@dataclass(frozen=True)
class Event:
    event_id: str
    shipment_id: str
    occurred_at: int
    status: str

    @classmethod
    def from_payload(cls, payload):
        try:
            event_id = uuid.UUID(payload["event_id"])
            occurred_at = payload["ts"]
            message = payload["msg"]
            shipment_id = message["id"]
            status = message["tag"]
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            raise ValueError("Expected event_id, ts, msg.id, and msg.tag") from exc
        if payload.get("event") != "tracking_update" or event_id.version != 4:
            raise ValueError("Expected a tracking_update with a UUIDv4 event_id")
        if type(occurred_at) is not int or not 0 <= occurred_at <= 253402300799:
            raise ValueError("ts must be an integer Unix timestamp in seconds")
        if not isinstance(shipment_id, str) or not shipment_id.strip():
            raise ValueError("msg.id must be a nonempty string")
        if not isinstance(status, str) or status not in STATUSES:
            raise ValueError("msg.tag must be a supported shipment status")
        return cls(str(event_id), shipment_id, occurred_at, status)

    @property
    def values(self):
        return self.shipment_id, self.occurred_at, self.event_id, self.status


class ProcessingError(Exception):
    """A delivery failure eligible for retry."""


class Inbox:
    def __init__(self, path):
        self.db = sqlite3.connect(path, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(SCHEMA)

    def close(self):
        self.db.close()

    @contextmanager
    def transaction(self, write=True):
        self.db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        try:
            yield
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def submit(self, event):
        with self.transaction():
            prior = self.db.execute(
                "SELECT shipment_id, occurred_at, event_id, status FROM events WHERE event_id = ?",
                (event.event_id,),
            ).fetchone()
            if prior is not None:
                if tuple(prior) != event.values:
                    raise ValueError(f"Event {event.event_id} has conflicting content")
                return "duplicate"
            self.db.execute(
                "INSERT INTO events(shipment_id, occurred_at, event_id, status) VALUES (?, ?, ?, ?)",
                event.values,
            )
        return "accepted"

    def process_next(self, after_write=None):
        with self.transaction():
            event = self.db.execute(
                """
                SELECT shipment_id, occurred_at, event_id, status, attempts
                FROM events WHERE state = 'pending' ORDER BY attempts, rowid LIMIT 1
                """
            ).fetchone()
            if event is None:
                return None
            event_id = event["event_id"]
            attempts = event["attempts"] + 1
            self.db.execute("SAVEPOINT projection")
            try:
                self.db.execute(UPSERT_SHIPMENT, tuple(event)[:4])
                if after_write is not None:
                    after_write(event_id)
            except ProcessingError as exc:
                self.db.execute("ROLLBACK TO projection")
                state = "dead" if attempts >= MAX_ATTEMPTS else "pending"
                error = str(exc)
            else:
                state, error = "processed", None
            self.db.execute("RELEASE projection")
            self.db.execute(
                "UPDATE events SET state = ?, attempts = ?, last_error = ? WHERE event_id = ?",
                (state, attempts, error, event_id),
            )
            self.db.execute(
                "INSERT INTO attempt_log(event_id, attempt, outcome, error) VALUES (?, ?, ?, ?)",
                (event_id, attempts, state, error),
            )
            return {"event_id": event_id, "attempt": attempts, "state": state}

    def requeue(self, event_id):
        with self.transaction():
            result = self.db.execute(
                """
                UPDATE events SET state = 'pending', attempts = 0, last_error = NULL
                WHERE event_id = ? AND state = 'dead'
                """,
                (event_id,),
            )
            return result.rowcount == 1

    def rebuild(self):
        with self.transaction():
            self.db.execute("DELETE FROM shipments")
            self.db.execute(
                """
                INSERT INTO shipments (shipment_id, occurred_at, event_id, status)
                SELECT shipment_id, occurred_at, event_id, status FROM (
                    SELECT shipment_id, occurred_at, event_id, status,
                           ROW_NUMBER() OVER (
                               PARTITION BY shipment_id ORDER BY occurred_at DESC, event_id DESC
                           ) AS recency
                    FROM events WHERE state = 'processed'
                ) WHERE recency = 1
                """
            )

    def snapshot(self):
        with self.transaction(write=False):
            states = {"pending": 0, "processed": 0, "dead": 0}
            states.update(self.db.execute("SELECT state, count(*) FROM events GROUP BY state"))
            shipments = [
                dict(row) for row in self.db.execute(
                    "SELECT shipment_id, status, occurred_at, event_id FROM shipments ORDER BY shipment_id"
                )
            ]
            return {"states": states, "shipments": shipments}

    def history(self, event_id):
        return [
            dict(row) for row in self.db.execute(
                "SELECT attempt, outcome, error FROM attempt_log WHERE event_id = ? ORDER BY sequence",
                (event_id,),
            )
        ]


def import_file(inbox, path):
    counts = {"accepted": 0, "duplicate": 0}
    with Path(path).open(encoding="utf-8") as source:
        for line_number, line in enumerate(source, start=1):
            if not line.strip():
                continue
            try:
                result = inbox.submit(Event.from_payload(json.loads(line)))
            except ValueError as exc:
                raise ValueError(f"{path}:{line_number}: {exc}") from exc
            counts[result] += 1
    return counts


def drain(inbox, after_write=None):
    attempts = []
    while True:
        result = inbox.process_next(after_write)
        if result is None:
            return attempts
        attempts.append(result)


def demo():
    failure_id = "00000000-0000-4000-8000-000000000004"
    fixture = Path(__file__).with_name("fixtures") / "deliveries.jsonl"

    def inject_failure(event_id):
        if event_id == failure_id:
            raise ProcessingError("worker stopped after updating the shipment")

    with TemporaryDirectory() as directory:
        inbox = Inbox(Path(directory) / "replay.db")
        try:
            imported = import_file(inbox, fixture)
            attempts = drain(inbox, inject_failure)
            before_recovery = inbox.snapshot()
            inbox.requeue(failure_id)
            recovered = drain(inbox)
            before_rebuild = inbox.snapshot()
            inbox.rebuild()
            after_rebuild = inbox.snapshot()
            return {
                "imported": imported,
                "before_recovery": before_recovery,
                "failed_attempts": [a for a in attempts if a["event_id"] == failure_id],
                "recovered": recovered,
                "final": after_rebuild,
                "rebuild_equal": before_rebuild == after_rebuild,
                "recovery_history": inbox.history(failure_id),
            }
        finally:
            inbox.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="reconciliation.db")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("demo")
    ingest = commands.add_parser("ingest")
    ingest.add_argument("file")
    commands.add_parser("work")
    commands.add_parser("status")
    commands.add_parser("rebuild")
    requeue = commands.add_parser("requeue")
    requeue.add_argument("event_id")
    history = commands.add_parser("history")
    history.add_argument("event_id")
    args = parser.parse_args()

    if args.command == "demo":
        print(json.dumps(demo(), indent=2))
        return
    inbox = Inbox(args.db)
    try:
        if args.command == "ingest":
            result = import_file(inbox, args.file)
        elif args.command == "work":
            result = drain(inbox)
        elif args.command == "requeue":
            result = {"requeued": inbox.requeue(args.event_id)}
        elif args.command == "history":
            result = inbox.history(args.event_id)
        else:
            if args.command == "rebuild":
                inbox.rebuild()
            result = inbox.snapshot()
        print(json.dumps(result, indent=2))
    except ValueError as exc:
        parser.exit(2, f"{exc}\n")
    finally:
        inbox.close()


if __name__ == "__main__":
    main()
