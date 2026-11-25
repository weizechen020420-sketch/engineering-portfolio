# Product funnel by market

Variant A appears ahead on the dashboard even though variant B converts better in both markets. A gets most of its traffic from the higher-converting market. This project rebuilds the conversion funnel from event records and shows how the comparison changes when both variants use the same market mix.

## Run the analysis

Use Python 3.9 or later with SQLite 3.25 or later. The example generates its own event file. `--events` also saves that file for inspection.

```sh
python3 mix_shift.py --events example.csv
python3 funnel.py example.csv --start 2027-01-01T00:00:00Z \
  --end 2027-01-02T00:00:00Z --as-of 2027-01-05T00:00:00Z \
  --hours 24 --unit A-APAC-00
python3 -m unittest discover -v
```

Without `--events`, `python3 mix_shift.py` prints both snapshots and removes the temporary event file. The committed result is [fixtures/mix-shift-result.json](fixtures/mix-shift-result.json).

## Which events count

The CSV has `event_id,unit_id,kind,occurred_at,available_at,variant,market`. `kind` is `exposure`, `activation` or `conversion`. Only exposure records carry `variant` and `market`. Times include seconds and an explicit UTC offset. The export must include exposure history leading up to the cohort window because each unit belongs to the variant and market of its first visible exposure.

SQLite filters to rows available by the cutoff, collapses matching payloads under the same event ID and removes all visible versions of a conflicting ID. It picks the first eligible record per stage in event time. The exposure window includes its start and excludes its end. Activation must be after exposure, conversion must be after activation, and both must land by the attribution deadline. Ties within a stage use the event ID. Each unit counts once and stays in its first variant if it crosses over. The headline rates exclude units whose deadline is still open. The `--unit` view traces an assignment to the selected event IDs and UTC timestamps.

The report shows both conversion per exposed unit and conversion per activated unit. The standardized comparison weights each variant's market conversion rates by the pooled market shares. A variant needs observations in every pooled market to produce that figure. The weighted rates describe this cohort. Estimating a causal effect would require an assignment design and corresponding uncertainty analysis.

## What changed at the second cutoff

The seeded scenario has 473 authored rows, including one exact repeat, one reused ID with conflicting payloads and four conversions that arrived late. The cohort contains 200 units. The first report counted 62 conversions for A and 34 for B. The second includes the four late records and counts 64 and 36. The denominator stays at 100 per variant. One unit crosses over and remains assigned to A.

| Second cutoff | A | B |
| --- | ---:| ---:|
| APAC | 60/80 (75%) | 16/20 (80%) |
| EMEA | 4/20 (20%) | 20/80 (25%) |
| Aggregate | 64/100 (64%) | 36/100 (36%) |
| Standardized to 50% APAC and 50% EMEA | 47.5% | 52.5% |

The sample plants the market mix and late arrivals so the expected result is auditable. A late exposure or a newly visible ID conflict can also change a later report. The cutoff describes an available data snapshot, so preserve its source export to replay a published metric.
