import base64
import hashlib
import hmac
import importlib
import json
from pathlib import Path
import unittest
from unittest.mock import Mock

from cloud import DynamoInbox, EventConflict, MAX_BODY_BYTES, process_batch, queue_message, receive
from concurrent_replay import replay
from reconcile import Event


SECRET = b"synthetic-test-key"
BODY = {
    "event": "tracking_update", "event_id": "00000000-0000-4000-8000-000000000001",
    "ts": 1700000000, "msg": {"id": "Parcel-001", "tag": "Delivered", "carrier_extra": "example"},
}
EVENT = Event.from_payload(BODY)


def signed(body, encoded=False):
    digest = hmac.digest(SECRET, body, hashlib.sha256)
    return {
        "body": base64.b64encode(body).decode("ascii") if encoded else body.decode("utf-8"),
        "isBase64Encoded": encoded,
        "headers": {"AfterShip-Hmac-Sha256": base64.b64encode(digest).decode("ascii")},
    }


class IntakeContract(unittest.TestCase):
    def test_original_body_signature_and_minimal_normalized_message(self):
        payload = json.dumps(BODY, indent=2).encode("utf-8")
        publish = Mock()
        result = receive(signed(payload), SECRET, publish)
        self.assertEqual(result["statusCode"], 202)
        publish.assert_called_once_with(queue_message(EVENT))
        queued = json.loads(publish.call_args.args[0])
        self.assertEqual(queued["msg"], {"id": "Parcel-001", "tag": "Delivered"})

    def test_gateway_base64_decodes_before_checking_signature(self):
        publish = Mock()
        request = signed(json.dumps(BODY).encode("utf-8"), encoded=True)
        self.assertEqual(receive(request, SECRET, publish)["statusCode"], 202)
        publish.assert_called_once()

    def test_modified_or_non_ascii_signature_is_rejected(self):
        request = signed(json.dumps(BODY).encode("utf-8"))
        request["body"] += "\n"
        publish = Mock()
        self.assertEqual(receive(request, SECRET, publish)["statusCode"], 401)
        request["headers"] = {"aftership-hmac-sha256": "ż"}
        self.assertEqual(receive(request, SECRET, publish)["statusCode"], 401)
        publish.assert_not_called()

    def test_byte_limit_applies_to_unicode_and_encoded_bodies(self):
        publish = Mock()
        for body, encoded in [("é".encode("utf-8") * MAX_BODY_BYTES, False),
                              (b"x" * (MAX_BODY_BYTES + 1), True)]:
            with self.subTest(encoded=encoded):
                self.assertEqual(receive(signed(body, encoded), SECRET, publish)["statusCode"], 413)
        publish.assert_not_called()

    def test_invalid_base64_or_authenticated_payload_is_rejected(self):
        publish = Mock()
        self.assertEqual(receive({"body": "!", "isBase64Encoded": True}, SECRET, publish)["statusCode"], 400)
        for body in (b"[42]", b"{", b"\xff", b"[" * 3000):
            with self.subTest(body_size=len(body)):
                self.assertEqual(receive(signed(body, encoded=True), SECRET, publish)["statusCode"], 400)
        publish.assert_not_called()

    def test_large_shipment_identifier_is_rejected_before_queueing(self):
        publish = Mock()
        body = {**BODY, "msg": {**BODY["msg"], "id": "é" * 257}}
        request = signed(json.dumps(body).encode("utf-8"))
        self.assertEqual(receive(request, SECRET, publish)["statusCode"], 400)
        publish.assert_not_called()

    def test_failed_enqueue_yields_retryable_response(self):
        publish = Mock(side_effect=TimeoutError)
        request = signed(json.dumps(BODY).encode("utf-8"))
        with self.assertLogs("cloud", level="WARNING"):
            result = receive(request, SECRET, publish)
        self.assertEqual(result["statusCode"], 503)
        publish.assert_called_once()


class BatchContract(unittest.TestCase):
    def test_only_failed_message_ids_are_returned(self):
        store = Mock(side_effect=[EventConflict, "duplicate", "stale"])
        valid = queue_message(EVENT)
        batch = {"Records": [
            {"messageId": "conflict", "body": valid},
            {"messageId": "poison", "body": "{"},
            {"messageId": "already-delivered", "body": valid},
            {"messageId": "late-event", "body": valid},
        ]}
        with self.assertLogs("cloud", level="WARNING"):
            result = process_batch(batch, store)
        self.assertEqual(result["batchItemFailures"], [{"itemIdentifier": "conflict"}, {"itemIdentifier": "poison"}])
        self.assertEqual(store.call_count, 3)


class TransactionCancelled(Exception):
    response = {"Error": {"Code": "TransactionCanceledException"}}


class DynamoContract(unittest.TestCase):
    def setUp(self):
        self.client = Mock()
        self.store = DynamoInbox(self.client, "tracking")

    def transaction(self, index=0):
        return self.client.transact_write_items.call_args_list[index].kwargs["TransactItems"]

    def submitted_item(self):
        return self.transaction()[0]["Put"]["Item"]

    def test_new_event_and_projection_are_in_same_transaction(self):
        self.assertEqual(self.store.submit(EVENT), "applied")
        operations = self.transaction()
        self.assertEqual(operations[0]["Put"]["ConditionExpression"], "attribute_not_exists(pk)")
        projection = operations[1]["Update"]
        self.assertEqual(projection["Key"], {"pk": {"S": "shipment#Parcel-001"}})
        self.assertEqual(projection["ConditionExpression"], "attribute_not_exists(#version) OR #version < :version")
        version = projection["ExpressionAttributeValues"][":version"]["S"]
        self.assertEqual(version, f"001700000000:{EVENT.event_id}")
        self.client.get_item.assert_not_called()

    def test_duplicate_is_identified_with_consistent_read(self):
        self.client.transact_write_items.side_effect = TransactionCancelled
        self.client.get_item.side_effect = lambda **kw: {"Item": self.submitted_item()}
        self.assertEqual(self.store.submit(EVENT), "duplicate")
        self.client.get_item.assert_called_once_with(
            TableName="tracking", Key=self.submitted_item_key(), ConsistentRead=True,
        )
        self.assertEqual(self.client.transact_write_items.call_count, 1)

    def submitted_item_key(self):
        return {"pk": self.submitted_item()["pk"]}

    def test_conflicting_event_is_never_acknowledged(self):
        self.client.transact_write_items.side_effect = TransactionCancelled
        self.client.get_item.side_effect = lambda **kw: {
            "Item": {**self.submitted_item(), "status": {"S": "OutForDelivery"}},
        }
        with self.assertRaises(EventConflict):
            self.store.submit(EVENT)
        self.assertEqual(self.client.transact_write_items.call_count, 1)

    def test_stale_event_is_recorded_only_if_projection_is_already_ahead(self):
        self.client.transact_write_items.side_effect = [TransactionCancelled(), {}]
        self.client.get_item.return_value = {}
        self.assertEqual(self.store.submit(EVENT), "stale")
        latest = self.transaction(1)
        self.assertEqual(latest[0], self.transaction()[0])
        guard = latest[1]["ConditionCheck"]
        self.assertEqual(guard["ConditionExpression"], "#version >= :version")
        self.assertEqual(
            guard["ExpressionAttributeValues"][":version"],
            self.transaction()[1]["Update"]["ExpressionAttributeValues"][":version"],
        )

    def test_recovers_when_another_worker_finishes_between_attempts(self):
        self.client.transact_write_items.side_effect = TransactionCancelled
        committed = iter([False, True])
        self.client.get_item.side_effect = lambda **kw: (
            {"Item": self.submitted_item()} if next(committed) else {}
        )
        self.assertEqual(self.store.submit(EVENT), "duplicate")
        self.assertEqual(self.client.get_item.call_count, 2)

    def test_ambiguous_cancellation_and_connection_failures_propagate(self):
        self.client.transact_write_items.side_effect = TransactionCancelled
        self.client.get_item.return_value = {}
        with self.assertRaises(TransactionCancelled):
            self.store.submit(EVENT)
        self.client.reset_mock()
        self.client.transact_write_items.side_effect = TimeoutError
        with self.assertRaises(TimeoutError):
            self.store.submit(EVENT)
        self.client.get_item.assert_not_called()


class ReplayAndTemplate(unittest.TestCase):
    def test_replay_checks_final_projection_after_concurrent_recovery(self):
        report, _ = replay(count=12, intake_threads=3, worker_threads=2)
        self.assertEqual(report["signed_intake"], {"accepted": 36, "duplicate": 12})
        self.assertEqual(report["first_attempts"], 38)
        self.assertEqual(report["before_recovery"]["dead"], 1)
        self.assertEqual(report["recovered_events"], 1)
        self.assertEqual(report["expected_delivered_shipments"], 12)
        self.assertTrue(report["projection_matches_rebuild"])

    def test_iac_wires_handlers_redrive_and_partial_ack_contract(self):
        template = json.loads(Path(__file__).with_name("template.json").read_text())
        resources = template["Resources"]
        intake = resources["Intake"]["Properties"]
        worker = resources["Worker"]["Properties"]
        for function in (intake, worker):
            module, function_name = function["Handler"].split(".")
            self.assertTrue(callable(getattr(importlib.import_module(module), function_name)))
        webhook_source = intake["Events"]["TrackingWebhook"]["Properties"]
        self.assertEqual(webhook_source["PayloadFormatVersion"], "2.0")
        source = worker["Events"]["PollDeliveries"]["Properties"]
        self.assertIn("ReportBatchItemFailures", source["FunctionResponseTypes"])
        self.assertEqual(source["Queue"], {"Fn::GetAtt": ["Deliveries", "Arn"]})
        queue = resources["Deliveries"]["Properties"]
        self.assertEqual(queue["RedrivePolicy"]["deadLetterTargetArn"], {"Fn::GetAtt": ["DeliveryDeadLetters", "Arn"]})
        timeout = worker.get("Timeout", template["Globals"]["Function"]["Timeout"])
        self.assertGreaterEqual(queue["VisibilityTimeout"], 6 * timeout)


if __name__ == "__main__":
    unittest.main()
