# Order ledger audit

Compare a store's payment records with a separate settlement export. The audit shows which orders need a second look and traces each difference to its source rows. A saved cutoff lets an analyst see why an order was still open in yesterday's report.

The audit compares captures and refunds separately because netting them can hide an error. In the sample, order `O-101` nets to 4,000 cents on both sides. A capture and a refund are each 500 cents below the amounts in the order ledger. The audit surfaces both differences.

## Run the audit

Run these commands from the project directory with Python 3.9 or later.

```sh
python3 audit.py fixtures/orders.synthetic.csv fixtures/settlements.synthetic.csv
python3 -m unittest discover -s tests -v
```

Use `--output report.json` to save a report. For a scheduled check, `--fail-on-findings` returns exit code 1 after producing the JSON if any record or source row needs review. A malformed export header or unreadable file returns exit code 2.

## Reconcile a period at a cutoff

The batch command uses SQLite 3.33 or newer. In each input, `booked_at` assigns an event to a period and `available_at` records when that event reached the export. The period includes `--start` and excludes `--end`. Events available exactly at `--as-of` are included. The timestamp parser normalizes explicit offsets to UTC.

```sh
python3 batch_audit.py --db reconcile.db run fixtures/orders.window.csv fixtures/settlements.window.csv \
  --start 2026-10-01T00:00:00Z --end 2026-11-01T00:00:00Z --as-of 2026-11-01T00:00:00Z
```

The result marks `LATE` for review. Run the same command with `--as-of 2026-11-01T12:00:00Z`. The settlement that arrived at 10:00 UTC closes the difference, and the noon repeat counts once. The saved midnight report still shows the order as open. `PAST-REFUND` matches in both runs because both exports agree on October activity, even when the capture fell in a previous period.

```sh
python3 batch_audit.py --db reconcile.db explain RUN_ID LATE
```

Replace `RUN_ID` with the report's `run_id`. The explanation returns the filtered source rows, original line numbers, raw fields and staging decisions. A source digest identifies the exact CSV behind each line number. Input selection counts show how many rows were accepted, filtered, deduplicated or excluded. Invalid timestamp rows enter the input issue list because the audit cannot assign them a reliable period.

The batch command copies and hashes the source bytes in chunks. A run ID combines both SHA-256 digests, the cutoffs, and the report schema version. SQLite stages the rows, quarantines conflicting versions of the same source event, and saves the report in one transaction. Two retries of the same manifest get the same result and keep a single run. Corrected export bytes or a different cutoff create a new run.

## Input and output

Both CSV exports use `event_id,order_id,currency,event_type,amount_minor`. The batch command adds `booked_at,available_at` after those columns. Capture amounts are positive, refund amounts are negative, and each amount is an integer in its currency's smallest unit. The batch compares period activity. The static command also checks lifetime refunds against captures, so its exports need the original captures that the refunds refer to.

SQLite groups the accepted rows by order and currency and sums captures and refunds separately. The JSON gives totals, observed-minus-expected differences, findings, and source IDs for each pair. Refund totals and refund differences use refund magnitudes. Separate row findings include the export name, line number, and reason. Exact repeats count once. When the same export contains conflicting versions of an event ID, every conflicting row goes to the issue list. Invalid rows and conflicts flag any remaining totals for that order for review.

## Sample results

The synthetic exports produce **10 order and currency pairs**, with **2 matched and 8 flagged for review**. Four source rows need attention. They contain one exact repeat, two conflicting versions of the same ID, and one refund with the wrong sign.

| Order | Finding |
|---|---|
| `O-100` | Two partial refunds reconcile with one aggregate settlement refund after deduplication. |
| `O-101` | Equal net balances hide different capture and refund totals. |
| `O-102` | The store reports HKD while the settlement export reports USD. |
| `O-105` | A settlement ID has two different values, leaving an unresolved capture. |
| `O-106` | The two exports agree, but both report refunds above the captured amount. |

## Fault injection benchmark

```sh
python3 benchmark.py --orders 10000 --seed 2027
```

The generator writes 40,000 synthetic source rows and plants 500 examples of each fault type in the JSON summary. A separate group of 500 exact repeats checks that deduplication keeps a matching order out of the review queue. Both decision methods use the same staged rows. The net-only decision compares capture minus refund per order and currency. The full audit compares the two totals independently and includes source-row findings.

| Cutoff | Orders needing review | Found by net-only | Found by full audit | False positives, full audit |
|---|---:|---:|---:|---:|
| Midnight after close | 3,000 | 2,500 | 3,000 | 0 |
| Next midnight | 2,500 | 2,000 | 2,500 | 0 |

The 500 misses have offsetting capture and refund differences. At the second cutoff, 500 late settlements have arrived. The benchmark reruns the earlier cutoff against the same database and compares the saved report for equality. See [the benchmark output](fixtures/benchmark-result.json) for results by fault type.
