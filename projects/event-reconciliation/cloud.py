"""API Gateway and SQS Lambda handlers for the shipment event inbox."""

import base64
from functools import lru_cache
import hashlib
import hmac
import json
import logging
import os
from time import monotonic

from reconcile import Event


MAX_BODY_BYTES = 64 * 1024
SIGNATURE_HEADER = "aftership-hmac-sha256"
LOGGER = logging.getLogger(__name__)


class DeliveryError(ValueError):
    """An HTTP request rejected before queueing."""

    def __init__(self, status, code):
        super().__init__(code)
        self.status = status
        self.code = code


def response(status, code):
    return {
        "statusCode": status,
        "headers": {"content-type": "application/json"},
        "body": json.dumps({"result": code}),
    }


def decode_body(request):
    body = request.get("body")
    if not isinstance(body, str):
        raise DeliveryError(400, "missing_body")
    encoded = request.get("isBase64Encoded", False)
    if len(body) > (4 * ((MAX_BODY_BYTES + 2) // 3) if encoded else MAX_BODY_BYTES):
        raise DeliveryError(413, "body_too_large")
    try:
        raw = base64.b64decode(body, validate=True) if encoded else body.encode("utf-8")
    except ValueError as exc:
        raise DeliveryError(400, "invalid_encoding") from exc
    if len(raw) > MAX_BODY_BYTES:
        raise DeliveryError(413, "body_too_large")
    return raw


def event_from_message(message):
    event = Event.from_payload(json.loads(message))
    if len(event.shipment_id.encode("utf-8")) > 512:
        raise ValueError("msg.id exceeds 512 bytes")
    return event


def signed_delivery(request, secret):
    raw = decode_body(request)
    headers = {key.lower(): value for key, value in (request.get("headers") or {}).items()}
    provided = headers.get(SIGNATURE_HEADER, "")
    expected = base64.b64encode(hmac.digest(secret, raw, hashlib.sha256))
    if not isinstance(provided, str) or not provided.isascii() or not hmac.compare_digest(
        provided.encode("ascii"), expected,
    ):
        raise DeliveryError(401, "invalid_signature")
    try:
        return event_from_message(raw.decode("utf-8"))
    except (ValueError, RecursionError) as exc:
        raise DeliveryError(400, "invalid_event") from exc


def queue_message(event):
    return json.dumps({
        "event": "tracking_update",
        "event_id": event.event_id,
        "ts": event.occurred_at,
        "msg": {"id": event.shipment_id, "tag": event.status},
    }, separators=(",", ":"))


def receive(request, secret, send):
    try:
        event = signed_delivery(request, secret)
    except DeliveryError as error:
        return response(error.status, error.code)
    try:
        send(queue_message(event))
    except Exception as error:
        LOGGER.warning("Queue delivery failed (%s)", type(error).__name__)
        return response(503, "queue_unavailable")
    return response(202, "queued")


def process_batch(request, store):
    failed = []
    for message in request["Records"]:
        identifier = message["messageId"]
        try:
            store(event_from_message(message["body"]))
        except Exception as error:
            LOGGER.warning("SQS message %s needs retry (%s)", identifier, type(error).__name__)
            failed.append({"itemIdentifier": identifier})
    return {"batchItemFailures": failed}


class EventConflict(ValueError):
    """A duplicate event ID carrying new business data."""


def string(value):
    return {"S": value}


def number(value):
    return {"N": str(value)}


def cancelled(error):
    details = getattr(error, "response", {})
    return details.get("Error", {}).get("Code") == "TransactionCanceledException"


class DynamoInbox:
    """Record each event and advance the shipment only to a newer version."""

    def __init__(self, client, table):
        self.client = client
        self.table = table

    def duplicate(self, item):
        existing = self.client.get_item(
            TableName=self.table, Key={"pk": item["pk"]}, ConsistentRead=True,
        ).get("Item")
        if existing is None:
            return False
        if any(existing.get(field) != value for field, value in item.items()):
            raise EventConflict("Event ID already has different business data")
        return True

    def submit(self, event):
        item = {
            "pk": string(f"event#{event.event_id}"),
            "shipment": string(event.shipment_id),
            "source_time": number(event.occurred_at),
            "status": string(event.status),
        }
        put = {"Put": {
            "TableName": self.table,
            "Item": item,
            "ConditionExpression": "attribute_not_exists(pk)",
        }}
        shipment = {"pk": string(f"shipment#{event.shipment_id}")}
        version = string(f"{event.occurred_at:012d}:{event.event_id}")
        update = {"Update": {
            "TableName": self.table,
            "Key": shipment,
            "ConditionExpression": "attribute_not_exists(#version) OR #version < :version",
            "UpdateExpression": "SET #version = :version, #status = :status, event_id = :event_id",
            "ExpressionAttributeNames": {"#version": "version", "#status": "status"},
            "ExpressionAttributeValues": {
                ":version": version, ":status": item["status"], ":event_id": string(event.event_id),
            },
        }}
        try:
            self.client.transact_write_items(TransactItems=[put, update])
            return "applied"
        except Exception as error:
            if not cancelled(error):
                raise
        if self.duplicate(item):
            return "duplicate"

        # A late event belongs in the inbox even when its projection update would regress state.
        already_ahead = {"ConditionCheck": {
            "TableName": self.table,
            "Key": shipment,
            "ConditionExpression": "#version >= :version",
            "ExpressionAttributeNames": {"#version": "version"},
            "ExpressionAttributeValues": {":version": version},
        }}
        try:
            self.client.transact_write_items(TransactItems=[put, already_ahead])
            return "stale"
        except Exception as error:
            if cancelled(error) and self.duplicate(item):
                return "duplicate"
            raise


@lru_cache(maxsize=None)
def aws_client(service):
    import boto3

    return boto3.client(service)


@lru_cache(maxsize=1)
def webhook_secret(time_bucket):
    result = aws_client("secretsmanager").get_secret_value(
        SecretId=os.environ["WEBHOOK_SECRET_ARN"],
    )
    return result["SecretString"].encode("utf-8")


def ingress_handler(event, context):
    def send(body):
        aws_client("sqs").send_message(QueueUrl=os.environ["QUEUE_URL"], MessageBody=body)

    try:
        secret = webhook_secret(int(monotonic()) // 300)
    except Exception as error:
        LOGGER.warning("Secret lookup failed (%s)", type(error).__name__)
        return response(503, "configuration_unavailable")
    return receive(event, secret, send)


def worker_handler(event, context):
    inbox = DynamoInbox(aws_client("dynamodb"), os.environ["TABLE_NAME"])
    return process_batch(event, inbox.submit)
