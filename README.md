# Applied engineering portfolio

The projects cover an operational decision from several angles: measure it offline, review it before release, and recover or audit it after something goes wrong.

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

Run `python3 verify.py` from this directory. Use Python 3.9 or later with SQLite 3.33 or later. The runner executes each test suite, regenerates the saved examples, and compares the reports, decisions, and review page. Each project README also has commands for a single run.

The [release workflow](.github/workflows/verify.yml) runs this check on Python 3.9 and 3.13 when dispatched. `verify.py` also runs directly without GitHub.

## Two cases worth stepping through

Open the release review and expand the cross-mention slice. Both new errors are variants of one shipping scenario. The model's average cost fell, but the report shows which tickets would go to the wrong team.

Open the shipment replay and follow an event from a failed worker attempt to the dead-letter queue and back. The reconstructed projection agrees with the final projection across all 200 shipments in that run. The cloud handler tests exercise signed intake and item-level retry responses locally.
