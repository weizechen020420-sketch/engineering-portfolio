"""Exercise signed ingress, duplicate delivery and worker recovery without cloud access."""

import base64
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
import hmac
import json
from pathlib import Path
import random
from tempfile import TemporaryDirectory
from time import perf_counter
import uuid

from cloud import event_from_message, receive
from reconcile import Inbox, ProcessingError, drain


SHIPMENTS = 200
INTAKE_THREADS = 6
WORKER_THREADS = 3
SEED = 419


def sequence(index):
    return str(uuid.UUID(int=index + 1, version=4))


def inputs(count, secret):
    requests = []
    destination_events = {}
    failures = set()
    for shipment in range(count):
        shipment_id = f"parcel-{shipment:04d}"
        for index, status in enumerate(("InTransit", "OutForDelivery", "Delivered")):
            event_id = sequence(shipment * 3 + index)
            request = {
                "event": "tracking_update", "event_id": event_id, "ts": 1700000000 + index,
                "msg": {"id": shipment_id, "tag": status},
            }
            raw = json.dumps(request).encode("utf-8")
            signature = base64.b64encode(hmac.digest(secret, raw, hashlib.sha256)).decode("ascii")
            delivery = {"body": raw.decode("utf-8"), "headers": {"aftership-hmac-sha256": signature}}
            requests.append(delivery)
            if status == "Delivered":
                destination_events[shipment_id] = event_id
                requests.append(delivery)
                if shipment % 20 == 0:
                    failures.add(event_id)
    random.Random(SEED).shuffle(requests)
    return requests, destination_events, failures


def replay(count=SHIPMENTS, intake_threads=INTAKE_THREADS, worker_threads=WORKER_THREADS):
    secret = b"synthetic-replay-key"
    requests, final_events, failures = inputs(count, secret)
    start = perf_counter()
    with TemporaryDirectory() as directory:
        path = Path(directory) / "replay.db"
        primary = Inbox(path)

        def intake(request):
            connection = Inbox(path)
            accepted = []
            try:
                response = receive(request, secret, lambda body: accepted.append(
                    connection.submit(event_from_message(body)),
                ))
                if response["statusCode"] != 202:
                    raise AssertionError(response)
                return accepted[0]
            finally:
                connection.close()

        def fail_after_write(event_id):
            if event_id in failures:
                raise ProcessingError("simulated worker failure after projection write")

        def worker(_):
            connection = Inbox(path)
            try:
                return len(drain(connection, fail_after_write))
            finally:
                connection.close()

        try:
            primary.db.execute("PRAGMA journal_mode = WAL")
            with ThreadPoolExecutor(max_workers=intake_threads) as pool:
                intake_counts = Counter(pool.map(intake, requests))
            if intake_counts != {"accepted": count * 3, "duplicate": count}:
                raise AssertionError(f"Unexpected intake counts {intake_counts}")
            signed_intake_time = perf_counter() - start

            with ThreadPoolExecutor(max_workers=worker_threads) as pool:
                first_attempts = sum(pool.map(worker, range(worker_threads)))
            before = primary.snapshot()
            if any(row["event_id"] in failures for row in before["shipments"]):
                raise AssertionError("A failed transaction leaked into the shipment projection")
            if before["states"]["dead"] != len(failures):
                raise AssertionError("Unexpected dead-letter count")
            for event_id in sorted(failures):
                if not primary.requeue(event_id):
                    raise AssertionError(f"Could not requeue {event_id}")
            recovered = drain(primary)
            final = primary.snapshot()
            if final["states"] != {"pending": 0, "processed": count * 3, "dead": 0}:
                raise AssertionError(f"Unexpected final state counts {final['states']}")
            primary.rebuild()
            same_after_rebuild = final == primary.snapshot()
            correct = {
                row["shipment_id"]: row["event_id"] for row in final["shipments"]
                if row["status"] == "Delivered"
            }
            if correct != final_events or not same_after_rebuild:
                raise AssertionError("Final shipment projection differs from the input history")
            return {
                "scenario": {
                    "shipments": count, "deliveries": len(requests), "seed": SEED,
                    "intake_threads": intake_threads, "worker_threads": worker_threads,
                },
                "signed_intake": dict(sorted(intake_counts.items())),
                "first_attempts": first_attempts,
                "before_recovery": before["states"],
                "recovered_events": len(recovered),
                "final": final["states"],
                "expected_delivered_shipments": len(correct),
                "projection_matches_rebuild": same_after_rebuild,
            }, {"intake_seconds": signed_intake_time, "total_seconds": perf_counter() - start}
        finally:
            primary.close()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timings", action="store_true")
    args = parser.parse_args()
    report, elapsed = replay()
    if args.timings:
        report["timings"] = elapsed
    print(json.dumps(report, indent=2))
