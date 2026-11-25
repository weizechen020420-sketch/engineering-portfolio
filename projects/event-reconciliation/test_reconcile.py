"""Contract checks for ingestion, ordering, and restart recovery."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import UUID

from reconcile import Event, Inbox, ProcessingError, demo, drain


def event(number, timestamp, status="Delivered", shipment_id="shipment"):
    event_id = UUID(int=number, version=4)
    return Event.from_payload({
        "event_id": str(event_id),
        "ts": timestamp,
        "event": "tracking_update",
        "msg": {"id": shipment_id, "tag": status},
    })


class InboxTest(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "test.db"
        self.inbox = Inbox(self.path)
        self.addCleanup(self.inbox.close)

    def test_duplicate_is_not_reprocessed_and_id_conflict_is_reported(self):
        original = event(1, 100)
        self.assertEqual(self.inbox.submit(original), "accepted")
        drain(self.inbox)
        self.assertEqual(self.inbox.submit(original), "duplicate")
        self.assertEqual(drain(self.inbox), [])
        with self.assertRaisesRegex(ValueError, "conflicting content"):
            self.inbox.submit(event(1, 100, "Expired"))
        self.assertEqual(len(self.inbox.history(original.event_id)), 1)

    def test_late_old_update_cannot_regress_current_status(self):
        self.inbox.submit(event(1, 100))
        self.inbox.submit(event(2, 80, "InTransit"))
        drain(self.inbox)
        self.assertEqual(self.inbox.snapshot()["shipments"][0]["status"], "Delivered")

    def test_equal_timestamp_tie_break_matches_regardless_of_arrival_order(self):
        best = event(9, 100, "Delivered")
        prior = event(1, 100, "InTransit")
        for ordered in ((best, prior), (prior, best)):
            with self.subTest(order=ordered):
                other = Inbox(":memory:")
                try:
                    for shipment_event in ordered:
                        other.submit(shipment_event)
                    drain(other)
                    self.assertEqual(other.snapshot()["shipments"][0]["event_id"], best.event_id)
                    baseline = other.snapshot()
                    other.rebuild()
                    self.assertEqual(baseline, other.snapshot())
                finally:
                    other.close()

    def test_failure_after_write_rolls_back_and_recovery_survives_restart(self):
        rejected = event(1, 100)
        self.inbox.submit(rejected)

        def fail_after_write(_):
            raise ProcessingError("injected failure")

        self.assertEqual(
            [attempt["state"] for attempt in drain(self.inbox, fail_after_write)],
            ["pending", "pending", "dead"],
        )
        self.assertEqual(self.inbox.snapshot()["shipments"], [])
        self.inbox.rebuild()
        self.assertEqual(self.inbox.snapshot()["shipments"], [])

        reopened = Inbox(self.path)
        try:
            self.assertTrue(reopened.requeue(rejected.event_id))
            self.assertFalse(reopened.requeue(rejected.event_id))
            drain(reopened)
            self.assertEqual(reopened.snapshot()["shipments"][0]["status"], "Delivered")
            self.assertEqual(
                [entry["outcome"] for entry in reopened.history(rejected.event_id)],
                ["pending", "pending", "dead", "processed"],
            )
        finally:
            reopened.close()

    def test_unexpected_error_rolls_back_the_whole_attempt(self):
        submitted = event(1, 100)
        self.inbox.submit(submitted)

        def crash_after_write(_):
            raise RuntimeError("unexpected worker exit")

        with self.assertRaisesRegex(RuntimeError, "unexpected worker exit"):
            self.inbox.process_next(crash_after_write)
        self.assertEqual(self.inbox.snapshot()["shipments"], [])
        self.assertEqual(self.inbox.history(submitted.event_id), [])
        self.assertEqual(self.inbox.process_next()["attempt"], 1)

    def test_parallel_duplicate_submission_accepts_one_event(self):
        submitted = event(1, 100)

        def submit():
            connection = Inbox(self.path)
            try:
                return connection.submit(submitted)
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=4) as workers:
            outcomes = list(workers.map(lambda _: submit(), range(12)))
        self.assertEqual(outcomes.count("accepted"), 1)
        self.assertEqual(outcomes.count("duplicate"), 11)
        self.assertEqual(len(drain(self.inbox)), 1)

    def test_rebuild_recovers_deleted_projection(self):
        for shipment_event in (event(1, 100), event(2, 70, shipment_id="other")):
            self.inbox.submit(shipment_event)
        drain(self.inbox)
        baseline = self.inbox.snapshot()
        self.inbox.db.execute("DELETE FROM shipments")
        self.inbox.rebuild()
        self.assertEqual(self.inbox.snapshot(), baseline)

    def test_malformed_payload_is_rejected_before_acceptance(self):
        for invalid in ([], {}, {"event_id": "bad"}, {
            "event_id": str(UUID(int=1, version=4)),
            "ts": True,
            "msg": {"id": "shipment", "tag": "Delivered"},
            "event": "tracking_update",
        }):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                Event.from_payload(invalid)

    def test_demo_evidence(self):
        result = demo()
        self.assertEqual(result["imported"], {"accepted": 4, "duplicate": 1})
        self.assertEqual(result["before_recovery"]["states"]["dead"], 1)
        self.assertEqual(result["final"]["states"]["processed"], 4)
        self.assertTrue(result["rebuild_equal"])


if __name__ == "__main__":
    unittest.main()
