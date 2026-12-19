# Applied engineering portfolio

**Would you ship an assistant that resolves 8.87 percentage points more requests in 48 hours?** In the [interactive release review](https://weizechen020420-sketch.github.io/liftcheck/release.html), switch to “知识库改版”. The experiment passes. The release stops because the candidate still requests a refund for ten times the authorized amount, among other failures.

[Replay the refund](https://weizechen020420-sketch.github.io/tooltrace/) · [Inspect the citation](https://weizechen020420-sketch.github.io/scopebench/) · [Trace a missing sample](https://weizechen020420-sketch.github.io/packetledger/) · [Reproduce all seven repositories](#reproduce-all-seven-repositories)

**中文导读**　从[联合评审](https://weizechen020420-sketch.github.io/liftcheck/release.html)进入，先看「知识库改版」，再查退款记录 T08。实验组的解决率提高了，但助手把获准退款的 9 元写成了 90 元。下面各项目用独立的模拟样例检验这些风险，未执行真实退款。

## Seven investigations

| Question | Evidence | Tests |
| --- | --- | ---: |
| Which orders cleared between two cutoffs? | [Ledger comparison](#which-orders-cleared-after-midnight) identified all 500 late settlements in 10,000 simulated orders. | 134 across this repository |
| Can an eight-sample freeze hide at a window boundary? | [Device Evidence Lab](https://github.com/weizechen020420-sketch/device-evidence-lab) checks 96 combinations of duration and starting position. | 75 |
| Where did five fewer routing errors go? | [AI Release Eval](https://github.com/weizechen020420-sketch/ai-release-eval) shows eight errors moved to manual review and three reviews became errors. | 56 |
| Could a retry inflate the sample count? | [PacketLedger](https://github.com/weizechen020420-sketch/packetledger) replays 260 receipts across 16 reconnects and checks every stored link to the original receipt. | 30 |
| When does stricter evidence selection discard a good answer? | [ScopeBench](https://github.com/weizechen020420-sketch/scopebench) tracks withdrawals across ten cutoffs. Raising the cutoff from 0.75 to 0.80 drops Q14 and Q17. | 36 |
| Can two failed runs hide a new fault? | [Tooltrace](https://github.com/weizechen020420-sketch/tooltrace) compares error codes and counts at each turn, including cases that failed in both runs. | 48 |
| Do the experiment and release decisions agree? | [LiftCheck](https://github.com/weizechen020420-sketch/liftcheck) recomputes the intervals from raw counts and checks six seeded problems against the joint decision. | 50 |

Each row uses its own evidence. Some projects share fixtures and test logic. These counts describe the software checks. They do not measure the number of independent trials or predict production performance.

## Reproduce all seven repositories

Download the seven trusted source trees into one parent directory. The [suite runner](verify_suite.py) accepts either clone names or the extracted GitHub ZIP names ending in `-main`. From this repository run the following command with Python 3.10+ and SQLite 3.33+.

```sh
python3 -B verify_suite.py
```

The runner works offline in temporary copies. It checks test discovery, reruns each project's tests, rebuilds selected outputs, and prints a [JSON summary](suite-results.json). The example should return exit code 0 and report **429 tests and 33 matched files**. The expected joint release verdict remains **BLOCK**. A decision to ship the faulty example would fail the check.

On Python 3.12.16 and 3.13.12 on macOS, 28 files matched byte for byte. Five LiftCheck files differed only in the final digits of confidence interval endpoints. The checker lists them under `numeric_matches` and allows an absolute difference of at most `1e-14` for those endpoints. Decisions, counts and other fields must still match. Use `--strict-bytes` to flag even those last-digit differences.

## Projects in this repository

The seven modules below cover offline evaluation, release review and operational recovery. They use authored cases, synthetic data and a [public sensor series](projects/telemetry-quality/).

**Start here** · [Run this repository](#run-the-portfolio) · [Compare ledger snapshots](#which-orders-cleared-after-midnight) · [Batch bilingual queries](#can-batching-keep-the-same-citations)

| Project | Evidence to open first |
| --- | --- |
| [Selective support routing](projects/support-routing-eval/) | [Held-out results](projects/support-routing-eval/benchmark-results.json). Compare two ways of sending uncertain tickets to manual review and read the individual errors. |
| [Bilingual procedure retrieval](projects/document-retrieval-eval/) | [Citation results](projects/document-retrieval-eval/results.json). Retrieve the effective procedure in English or Chinese and inspect where higher recall trades off against unsupported citations. |
| [Routing release review](projects/release-review/) | [Review page](projects/release-review/example.html) and a local web app with SQLite review history. The gate holds a candidate with fewer total errors because two new errors land in one slice. |
| [Shipment event reconciliation](projects/event-reconciliation/) | [Concurrent replay](projects/event-reconciliation/fixtures/concurrent-replay-result.json). Rebuild 200 shipment states after duplicates, late events, and worker failures. |
| [Order ledger audit](projects/order-ledger-audit/) | [Cutoff benchmark](projects/order-ledger-audit/fixtures/benchmark-result.json). Drill down from a mismatch to source rows and replay the same month-end snapshot. |
| [Product funnel by market](projects/product-funnel-analysis/) | [Two event cutoffs](projects/product-funnel-analysis/fixtures/mix-shift-result.json). Trace first exposures and late conversions, then see the variant ranking reverse after weighting both arms to the same market mix. |
| [Sensor recording quality](projects/telemetry-quality/) | [Stress comparison](projects/telemetry-quality/continuity-result.json). Inspect faults that disappear when each time window is checked in isolation. |

## Run the portfolio

Run `python3 verify.py` from this directory. Use Python 3.9 or later with SQLite 3.33 or later. The runner executes **134 tests** across seven projects and compares **14 regenerated files** byte for byte with the saved reports, decisions and review page. Run from the source tree. The archived V2 ZIP predates the two extensions below. Each project README also has commands for a single run.

The [release workflow](.github/workflows/verify.yml) runs this check on Python 3.9 and 3.13 when dispatched. `verify.py` also runs directly without GitHub.

## Which orders cleared after midnight?

[Compare two saved runs](projects/order-ledger-audit/compare_runs.py) for the same accounting period. The [replay](projects/order-ledger-audit/replay_diff.py) builds both snapshots in a temporary SQLite database, then reads them in one transaction. It checks the saved reports against their staged rows and verifies that the comparison leaves the database unchanged.

Run these commands from the repository root.

```sh
python3 projects/order-ledger-audit/replay_diff.py
python3 projects/order-ledger-audit/replay_diff.py --orders 10000
```

The small example follows order `LATE`. The settlement export shows zero at midnight and 8,500 USD cents at noon. A repeated settlement row at noon counts once. The larger replay uses 10,000 synthetic orders, 40,000 input rows and seed 2027.

| Outcome at noon UTC | Orders |
| --- | ---: |
| Late settlements correctly cleared | 500 |
| Unexpected clearances | 0 |
| Late settlements missed | 0 |
| Still needing review | 2,500 |

For your own runs, follow the [cutoff example](projects/order-ledger-audit/#reconcile-a-period-at-a-cutoff), then use `python3 compare_runs.py reconcile.db BEFORE_ID AFTER_ID --order LATE` from that project directory. Substitute the two run IDs. Remove `--order LATE` to inspect all changes.

One order can have multiple currency pairs. A missing pair or an unresolved mismatch keeps the order open. Orders with only rejected input rows appear in `excluded_only_orders` even if no currency total exists. Rows without an order ID appear in the overall issue counts. If a source file changed, inspect `changed_sources` before attributing a clearance to a late payment. The comparison can check the stored data but cannot confirm a bank transfer.

## Can batching keep the same citations?

[Batch queries](projects/document-retrieval-eval/batch_query.py) share one calibration. Source passages are selected by date and role. The example uses simulated roles and requires no account. Each input line contains one question. Blank lines are skipped and output retains the original line numbers.

```sh
cd projects/document-retrieval-eval
python3 batch_query.py example-questions.txt
python3 batch_query.py example-questions.txt --check-scope
python3 score_batch.py
```

The [comparison script](projects/document-retrieval-eval/score_batch.py) checks all 30 authored evaluation questions. The default batch returned exactly the same answer objects as the single-query loop, with one calibration instead of 30.

| Run | Correct citations out of 20 answerable | Unsupported citations out of 10 | Answerable questions declined |
| --- | ---: | ---: | ---: |
| Single query or default batch | 19 | 2 | 1 |
| Optional scope checks | 19 | 0 | 1 |

A manual can explain how to download an invoice without saying whether it proves residency. The optional checks withhold such citations and send the question for review. These rules were written after examining errors on this set. The second row is a regression result, and performance on unseen questions remains unknown. The missed question about an overdue refund still needs review.

## Two cases worth stepping through

Open the release review and expand the cross-mention slice. Both new errors are variants of one shipping scenario. The model's average cost fell, but the report shows which tickets would go to the wrong team.

Open the shipment replay and follow an event from a failed worker attempt to the dead-letter queue and back. The reconstructed projection agrees with the final projection across all 200 shipments in that run. The cloud handler tests exercise signed intake and item-level retry responses locally.
