# Shipment event reconciliation

A shipment can show as delivered before a delayed in-transit message reaches the receiver. This project keeps the event inbox separate from the customer-facing status and uses the source timestamp when applying each update.

The local replay uses SQLite. The AWS implementation includes the API Gateway and SQS handlers, a DynamoDB transaction adapter, and a SAM template for the two functions, queues, table, and alarms. The test suite runs both the local replay and the cloud request contracts on a laptop.

## Run the replay

Requires Python 3.9+ with SQLite 3.25+.

```sh
python3 reconcile.py demo
python3 concurrent_replay.py
python3 -m unittest -v
```

The demo imports five simulated deliveries. Four are unique and one is a repeat. The first shipment remains delivered when an earlier update arrives late. A worker failure on the second shipment occurs after the status write, so the status stays at out for delivery while the worker retries. After three attempts, the event goes to the dead-letter state. Requeuing it after removing the fault applies the delivered status. Rebuilding the read model from the processed inbox gives the same result.

To inspect a persistent database:

```sh
python3 reconcile.py --db demo.db ingest fixtures/deliveries.jsonl
python3 reconcile.py --db demo.db work
python3 reconcile.py --db demo.db status
python3 reconcile.py --db demo.db history 00000000-0000-4000-8000-000000000004
python3 reconcile.py --db demo.db rebuild
```

## What the inbox preserves

| Condition | Result |
|---|---|
| A delivery repeats an event ID with the same normalized values | One inbox row and at most one successful processing attempt. |
| A delivery reuses an event ID with a different shipment, source time, or status | Ingestion reports a conflict and preserves the original event. |
| An older or equal-time update arrives after another update | The newest source timestamp wins. Equal timestamps use a stable event-ID sort order. |
| The worker fails after writing the new status | The savepoint rolls back the projection write. The attempt result and failure reason remain in the ledger. |
| The read model is lost | The rebuild selects the newest successfully processed event for each shipment in one transaction. |

Ingestion commits one line at a time. If it encounters a malformed record, it reports the file and line and preserves previously accepted records. A corrected file can be imported again. A SQLite write transaction serializes the worker's read, projection update and attempt record so two local workers cannot claim the same event.

## Concurrent replay

The seeded scenario sends **800 signed deliveries** for **200 shipments** across six intake threads. The 200 duplicate deliveries are acknowledged and the inbox retains 600 distinct events. Three worker threads make 620 processing attempts in the first run. Ten events deliberately fail after the status write and reach the dead-letter state after three attempts each. The replay checks that those writes rolled back, requeues the ten events, and verifies all 200 final shipment statuses against the input history. Rebuilding from the inbox returns the same projection.

`fixtures/concurrent-replay-result.json` records the state and count checks. Add `--timings` to inspect elapsed time on your machine. The run uses the same signature verification as the API Gateway handler and substitutes a SQLite inbox for SQS and DynamoDB.

## AWS request path

1. API Gateway passes the original request body to the intake Lambda. It enforces a 64 KiB body limit, validates the base64 HMAC signature and the `tracking_update` fields, then puts only the event ID, shipment ID, source time, and status onto SQS. A successful enqueue returns HTTP 202. A queue error returns 503 so the sender can retry.
2. The SQS worker returns the specific message IDs that need another attempt. The standard queue can redeliver messages, so the worker treats an exact duplicate as complete. If an event ID is reused with different data, the worker returns it for redrive to the dead-letter queue.
3. The DynamoDB adapter writes the event and advances the shipment in one transaction. A condition on the shipment version prevents late writes. If the projection is already newer, a second transaction records the late event without changing the visible status. A strongly consistent read identifies a concurrent duplicate when the first write is cancelled.

The template uses a standard queue because the application orders events by `(source time, event ID)`. Arrival order can differ from source order. The queue separates request latency from processing latency, while the extra transaction for late events makes the already-ahead check explicit. The worker caps polling concurrency at four. CloudWatch alarms track queue age and visible dead-letter messages. The intake function caches the webhook secret for up to five minutes per runtime.

**Validation.** The Python tests exercise signed and base64-encoded API Gateway inputs, invalid signatures, queue failures, SQS partial-batch responses, and the DynamoDB request sequences using a mocked SDK client. They also check that the SAM template points to those handlers and enables partial-batch responses and redrive. The checked-in replay runs locally. The SAM stack is ready for integration validation in an AWS account with an existing Secrets Manager entry.

API references include the [AfterShip tracking webhook format](https://www.aftership.com/docs/tracking/2026-07/webhook/webhook-specifications), [AfterShip signature contract](https://www.aftership.com/docs/tracking/webhook/webhook-signature), [AWS Lambda's SQS processing model](https://docs.aws.amazon.com/lambda/latest/dg/with-sqs.html), and [DynamoDB transaction IAM actions](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/transaction-apis-iam.html).
