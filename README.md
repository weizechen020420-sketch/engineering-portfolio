# Engineering portfolio

**How does a sensor reading become a decision someone can trust?**

My work starts with electronic measurement and biomedical signals. I follow the same problem through inference on a device, delivery over an unreliable link, service monitoring and evaluation of the final answer.

[**Try Motion Relay**](https://weizechen020420-sketch.github.io/motion-relay/tour.html) · [Engineering notes](PATH.md) · [中文路线](PATH.md#中文导读) · [Run the tests](#run-the-portfolio)

## Five stages, twelve projects

Read down the middle column for the main sequence. The projects on the right test related problems in different settings. Each repository runs independently.

| Stage | Main investigation | Related experiments |
| :--- | :--- | :--- |
| **01 · Measurement** | [Device Evidence Lab](https://github.com/weizechen020420-sketch/device-evidence-lab#readme) uses frozen signals and synthetic CT scans to investigate what a sensor can resolve. | [WearCheck](https://github.com/weizechen020420-sketch/wearcheck#readme) traces a firmware regression to individual earbud readings. |
| **02 · Edge AI** | [Motion Relay](https://github.com/weizechen020420-sketch/motion-relay#readme) compares classifiers on unseen wearers and checks that Python, C99 and JavaScript agree. | [GapBench](https://github.com/weizechen020420-sketch/gapbench#readme) tests forecasting when recent sensor readings disappear. |
| **03 · Delivery** | [PacketLedger](https://github.com/weizechen020420-sketch/packetledger#readme) reconciles edge and server records across clock drift, retries and restarts. | [SyncClinic](https://github.com/weizechen020420-sketch/syncclinic#readme) resumes an interrupted API import without overwriting newer records. |
| **04 · Service reliability** | [Service Atlas](https://github.com/weizechen020420-sketch/service-atlas#readme) separates a regional incident from the global average and compares fallback policies. | [LocaleProof](https://github.com/weizechen020420-sketch/localeproof#readme) checks whether translated interfaces preserve variables and fit on screen. |
| **05 · AI evaluation** | [ScopeBench](https://github.com/weizechen020420-sketch/scopebench#readme) checks whether each answer cites a relevant source in English and Chinese. | [AI Release Eval](https://github.com/weizechen020420-sketch/ai-release-eval#readme) tests routing risk. [ToolTrace](https://github.com/weizechen020420-sketch/tooltrace#readme) audits agent actions. [LiftCheck](https://github.com/weizechen020420-sketch/liftcheck#readme) checks whether product changes actually helped. |

## Follow one wrist movement

1. [Inspect the input](https://weizechen020420-sketch.github.io/motion-relay/#signal). Compare a normal swing with a clipped recording.
2. [Change the classifier](https://weizechen020420-sketch.github.io/motion-relay/regression.html). Find an activity that gets worse when overall accuracy improves.
3. [Interrupt the connection](https://weizechen020420-sketch.github.io/motion-relay/wire.html). Find the message saved before its reply disappeared.
4. [Change the queue policy](https://weizechen020420-sketch.github.io/motion-relay/#delivery). Decide which type of late decision costs more.

[![Prioritizing reviews adds 36 on-time requests but loses 11 timely correct labels in this simulation.](motion.svg)](https://weizechen020420-sketch.github.io/motion-relay/#delivery)

The classification study uses public wrist recordings. Timing and failure scenarios are simulated. These AI-assisted projects describe engineering experiments, with no clinical or production deployment claims.

## Run the portfolio

Run `python3 verify.py` from this directory. Use Python 3.9 or later with SQLite 3.33 or later. The runner executes **134 tests** across seven projects and compares **14 regenerated files** byte for byte with the saved reports, decisions and review page. Run from the source tree. The archived V2 ZIP predates the two extensions below. Each project README also has commands for a single run.

The [release workflow](.github/workflows/verify.yml) runs this check on Python 3.9 and 3.13 when dispatched. `verify.py` also runs directly without GitHub.

## Experiment notes

<details>
<summary><strong>Seven smaller exercises in this repository</strong></summary>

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

</details>

<details>
<summary><strong>Device signals, model results and delivery policy</strong></summary>

## From wrist signal to delivered decision

What happens if an activity classifier is right and its message arrives too late? [Motion Relay](https://github.com/weizechen020420-sketch/motion-relay) connects electronic measurement, biomedical signal analysis, machine learning and network reliability in one reproducible case study.

| Investigation | Evidence |
| --- | --- |
| [Signal quality](https://weizechen020420-sketch.github.io/motion-relay/#signal) | Compare a synthetic swing, still input and clipped signal. Then inspect the [C99 memory budget](https://github.com/weizechen020420-sketch/motion-relay/blob/main/EDGE.md). |
| [Unseen participants](https://weizechen020420-sketch.github.io/motion-relay/#model) | Compare 499 and 552 correct predictions across 705 trials. [Review the gains and 20 regressions](https://github.com/weizechen020420-sketch/motion-relay/blob/main/CADENCE.md). |
| [Delivery policy](https://weizechen020420-sketch.github.io/motion-relay/#network) | Follow two messages before and after reprioritization. [Verify retry behavior with SQLite](https://github.com/weizechen020420-sketch/motion-relay/blob/main/RECEIVER.md). |
| [System outcome](https://weizechen020420-sketch.github.io/motion-relay/#delivery) | Read a [decision note for the next shift](PATH.md#an-asynchronous-decision-note) and reproduce the figure. |

The studies below explore related failures in international products, cloud services and data systems. The projects use AI assistance, cited public datasets and authored examples.

</details>

<details>
<summary><strong>Regional reliability, API recovery and localization</strong></summary>

## A regional service incident

[![Global on-time service is just over 99%, but none of the three Asia-Pacific policies clear both goals.](regions.svg)](https://weizechen020420-sketch.github.io/service-atlas/)

In [Service Atlas](https://weizechen020420-sketch.github.io/service-atlas/), compare **Global** and **APAC** at 09:40 UTC. The global average conceals a regional failure. A backup model restores the on-time rate, while the proportion of valid answers falls below 99.5%. Try the extra check, inspect estimated spend and export a handoff for the next shift. The estimates use assumed rates.

## Four more investigations

| Question | Experiment | Implementation |
| --- | --- | --- |
| Is an HTTP 200 enough to advance a cursor? | [Interrupt page two](https://weizechen020420-sketch.github.io/syncclinic/#restart-3). The transaction rolls back. The next worker still needs page two. | [HTTP client and SQLite transactions](https://github.com/weizechen020420-sketch/syncclinic/blob/main/replicator.py) |
| Can an import recover after the API points to an earlier page? | [Stop at three tickets](https://weizechen020420-sketch.github.io/syncclinic/#cycle-2) and click **Show recovery**. Only two additional requests are needed for nine complete records. | [Recovery data](https://github.com/weizechen020420-sketch/syncclinic/blob/main/repair.json) · [Audit queries](https://github.com/weizechen020420-sketch/syncclinic/blob/main/audit.sql) |
| How expensive is a faster inbox? | Compare [three indexes on 12,000 tickets](https://github.com/weizechen020420-sketch/syncclinic/blob/main/INDEXING.md). Verify identical results before looking at read work, insert overhead and allocated space. | [Query plans and independent result checks](https://github.com/weizechen020420-sketch/syncclinic/blob/main/plan.py) |
| Does a valid translation still fit? | [Repair missing variables](https://weizechen020420-sketch.github.io/localeproof/) and [compare four locales](https://weizechen020420-sketch.github.io/localeproof/preview.html). Check both the clipped text count and the added height required to wrap it. | [Shared validation rules](https://github.com/weizechen020420-sketch/localeproof/blob/main/localeproof.js) · [Browser measurements](https://github.com/weizechen020420-sketch/localeproof/blob/main/preview.html) |

## Reproduce the three service and localization projects

Put trusted copies of [SyncClinic](https://github.com/weizechen020420-sketch/syncclinic), [Service Atlas](https://github.com/weizechen020420-sketch/service-atlas) and [LocaleProof](https://github.com/weizechen020420-sketch/localeproof) alongside this repository. The [verification script](verify_labs.py) executes those projects locally. Use Python 3.9+ and Node.js 20+ on macOS or Linux. Both cloned folders and GitHub ZIP folders ending in `-main` are supported.

```sh
python3 -B verify_labs.py
```

The [saved run](lab-results.json) contains 36 SyncClinic tests, 16 Service Atlas tests and 22 LocaleProof tests. The verifier also checks the recovery snapshot, twelve ordered query results, 120 dashboard states and the regional service chart. These extra checks are separate from the **74 tests**. Actual text clipping varies by browser and font. Use the live layout review for that measurement.

**中文导读**　先选 [接口故障](https://weizechen020420-sketch.github.io/syncclinic/#restart-3)，观察接口成功时为什么只有三条记录入库。再看 [亚太故障](https://weizechen020420-sketch.github.io/service-atlas/) 的全球和分区差异。最后把 [模拟订阅界面](https://weizechen020420-sketch.github.io/localeproof/preview.html) 切到不同语言，比较改版前后的文字截断情况。

</details>

<details>
<summary><strong>Bilingual retrieval, AI evaluation and product experiments</strong></summary>

## Bilingual search and product analytics

**A search change passed all 30 development cases. Should it ship?** One new English query asked which invoice currencies were supported. The top article explained where to click. In Chinese, the same system declined to answer. [Inspect both results and the original article](https://weizechen020420-sketch.github.io/scopebench/review.html#H23).

[![The candidate improves on known queries but loses a new one and fails two challenge pairs. Hold the change.](release.svg)](https://weizechen020420-sketch.github.io/scopebench/review.html#H23)

### Three ways to review the work

| Start with a question | Evidence | How to check it |
| --- | --- | --- |
| **AI evaluation** · Can a search policy decline unsupported requests? | [ScopeBench release review](https://github.com/weizechen020420-sketch/scopebench/pull/1) · [AI selections](https://github.com/weizechen020420-sketch/scopebench/blob/main/AI_REVIEW.md) | Compare [a fix](https://weizechen020420-sketch.github.io/scopebench/review.html#Q12) with [a regression](https://weizechen020420-sketch.github.io/scopebench/review.html#H23). Change one language’s selection and re-score it. |
| **Software quality and support** · Could the next engineer reproduce a wrong reply? | [English handoff](https://github.com/weizechen020420-sketch/scopebench/blob/main/SUPPORT.md) · [Linux checks](https://github.com/weizechen020420-sketch/scopebench/actions/workflows/review.yml) | Run the four commands in the handoff. Check where the PDF request and the time zone request need different fixes. |
| **Product data** · Did a new help flow resolve more issues, or did the queue get easier? | [Interactive case mix](https://weizechen020420-sketch.github.io/liftcheck/mix.html) · [SQL](https://github.com/weizechen020420-sketch/liftcheck/blob/main/mix.sql) · [Decision brief](https://github.com/weizechen020420-sketch/liftcheck/blob/main/BRIEF.md) | Compare the observed gain of 88.75 per 1,000 with 94.45 under common weights. Then inspect why the largest apparent lift is on hold. |

**中文导读**　先看 [H23 发票币种](https://weizechen020420-sketch.github.io/scopebench/review.html#H23)，想一想文章为什么不足以回答问题。再打开 [客服实验](https://weizechen020420-sketch.github.io/liftcheck/mix.html)，对照两组用户的人数和咨询类别。最后查看 [英文交接单](https://github.com/weizechen020420-sketch/scopebench/blob/main/SUPPORT.md)，看下一位同事怎样复现问题。

## Further investigations

| Area | Try it | What to check |
| --- | --- | --- |
| AI operations | [Routing risk and capacity](https://github.com/weizechen020420-sketch/ai-release-eval#how-many-reviews-will-fit) | Compare 252 policy settings. A threshold that meets the validation budget needs 31 reviews for 30 available slots on the test set. |
| Product experiments | [Repeated A/B checks](https://weizechen020420-sketch.github.io/liftcheck/peeking.html) | On 20,000 simulated experiments with no true difference, false positives rise from 954 at the planned endpoint to 4,499 with 20 unadjusted looks. Compare with an independent probability calculation. |
| Bilingual retrieval | [Change one field](https://weizechen020420-sketch.github.io/scopebench/counterfactual.html) | Changing the language turns seven correct answers into six misses and one wrong citation. Of the 180 comparisons, 72 have a defined target. The remaining 108 are observational. |
| Telemetry and data quality | [Storage telemetry](https://weizechen020420-sketch.github.io/packetledger/grid-report.html) · [Clock drift](https://weizechen020420-sketch.github.io/packetledger/clocks.html) | The edge and cloud each have 20 rows. Only 17 source samples match. Check rows 16, 26 and 40 for a voltage conflict. |
| Hardware test automation | [WearCheck](https://github.com/weizechen020420-sketch/wearcheck) · [Product acceptance plan](https://github.com/weizechen020420-sketch/wearcheck/blob/main/PRODUCT.md) | Compare a C99 streaming implementation with a Python calculation on 96 groups. Audit six deliberately altered or missing report claims. |
| Biomedical imaging | [CT reconstruction](https://github.com/weizechen020420-sketch/device-evidence-lab#4-how-many-projections-does-the-reconstruction-need) | Compare two filters at 12, 36 and 108 views. For this synthetic phantom the filter with lower reconstruction error changes at 108 views. |

These experiments use synthetic or authored examples. The telemetry project below also includes a public sensor series. The results describe these inputs only. No private employer logs or patient records are included.

### From device testing to software quality

**Would you release firmware that passes five more devices?** In this paired earbud test, two previously healthy units start failing. [Inspect E14 in the live dashboard](https://weizechen020420-sketch.github.io/wearcheck/) to see the underlying samples, compare the automated report with its evidence and schedule the next hour of bench work.

[![Firmware A passes 11 of 24 pairs. B passes 16, but E14 and E16 go from passing to failing.](paired.svg)](https://weizechen020420-sketch.github.io/wearcheck/)

**中文导读**　先看 [E14 左耳](https://weizechen020420-sketch.github.io/wearcheck/) 的电流与运输模式退出时间。再看「AI 报告核验」里的 E04 右耳，报告错把失败写成通过。切到「复测安排」，锁定新增故障耳，观察 60 分钟内的工单怎样变化。

</details>

<details>
<summary><strong>Reproduce the original cross-repository benchmarks</strong></summary>

## Reproduce the original eight-project suite

Download trusted source trees as siblings in one directory. The [offline verifier](verify_suite.py) accepts clone names or GitHub ZIP folders ending in `-main`. Use Python 3.10+ with SQLite 3.33+.

| Repository | Tests | Rebuilt files |
| --- | ---: | ---: |
| [WearCheck](https://github.com/weizechen020420-sketch/wearcheck) | 61 | 4 |
| [PacketLedger](https://github.com/weizechen020420-sketch/packetledger) | 58 | 6 |
| [ScopeBench](https://github.com/weizechen020420-sketch/scopebench) | 87 | 7 |
| [AI Release Eval](https://github.com/weizechen020420-sketch/ai-release-eval) | 68 | 3 |
| [LiftCheck](https://github.com/weizechen020420-sketch/liftcheck) | 75 | 13 |
| [Device Evidence Lab](https://github.com/weizechen020420-sketch/device-evidence-lab) | 90 | 4 |
| [Engineering Portfolio](#projects-in-this-repository) | 134 | 14 |
| [Tooltrace](https://github.com/weizechen020420-sketch/tooltrace) · existing dependency for the joint release example | 48 | 3 |
| **Original suite** | **621** | **54** |

From this repository, run the first command for the full suite. The other commands separately verify the two charts against the exported cases and device pairs. Adjust the report paths for extracted ZIP folders.

```sh
python3 -B verify_suite.py --wearcheck
python3 -B release_chart.py ../scopebench/review.json --check
python3 -B paired_chart.py ../wearcheck/report.json --check
```

The [eight-repository result](extended-results.json) includes **621 tests and 54 matched files**. The default `python3 -B verify_suite.py` keeps the [seven-repository check](suite-results.json) available without WearCheck, with 560 tests and 50 matched files. The separate joint release example deliberately reports **BLOCK** with six reasons. The checks assert that these problems remain detectable.

On the reference macOS run, 49 files matched byte for byte. Five LiftCheck files differed only in interval endpoints, within an absolute tolerance of `1e-14`. The script lists the exceptions under `numeric_matches`. Use `--strict-bytes` to reject those differences. These counts refer to automated tests, some of which share inputs or logic.

</details>

<details>
<summary><strong>SQL and search walkthroughs</strong></summary>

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

</details>
