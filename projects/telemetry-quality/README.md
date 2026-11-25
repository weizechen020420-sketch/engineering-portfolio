# Sensor recording quality gate

A recorder can repeat its last value for eight samples and then recover. If the run straddles two report windows, each window can still have a normal value range. The gate checks complete sensor streams first, then attaches evidence to the report windows. It reports the sample indices of a plateau or the two observations around a timing deviation.

## Run

Python 3.9 or later is sufficient. These commands generate a sample, inspect it, and rerun the comparison.

```sh
python3 benchmark.py --split stress --csv sample.csv
python3 quality_gate.py sample.csv
python3 continuity_benchmark.py
python3 -B -m unittest discover -v
```

Recordings use `sensor,index,time_ms,value` as their header. Each sensor has its own index sequence. The input can contain interleaved streams and out-of-order rows. Use `--window`, `--period-ms`, `--low` and `--high` to match the recorder profile. `--partial-edges` limits the first and last report windows to the observed span. An interior gap still counts as missing.

For a scheduled ingest check, `--max-flagged 0` prints the same JSON and exits with status `3` if it flags any window. Invalid input exits with status `2`. The local window scanner is still available as `python3 telemetry_quality.py sample.csv`.

## Checks

| Finding | Evidence |
|---|---|
| Missing or repeated indices | Expected and observed counts per window. Conflicting duplicate payloads have a separate count. |
| Irregular cadence | The previous and current indices and the signed timestamp error. Expected elapsed time accounts for skipped indices. A cross-window deviation belongs to the later sample's window. |
| Clipping | Number of indices with at least one value at or beyond the supplied limits. |
| Plateau | The first index, last index, and repeated value. Missing samples, conflicting duplicates and clipped samples break a run. |

The cadence check uses the earliest timestamp at a repeated index. It flags deviations above 15% of the nominal period by default. The plateau check requires eight adjacent, exactly equal values. Change `--cadence-tolerance` or `--repeat-samples` when the recorder has a different jitter or quantization profile.

## Controlled test

Seed `7919` produces 24 synthetic streams with 12 windows each. The injected cases include freezes across a window boundary, shifts of 20% and 7% of one sampling interval, an entirely absent window, and a window with four simultaneous issues. The clean cases include low-amplitude signals and idle segments with quantized plateaus. [The captured report](continuity-result.json) scores whole-window and individual-reason detection.

| Method | Faulty windows found | False alarms | Precision | Recall |
|---|---:|---:|---:|---:|
| Window-local checks | 72 / 192 | 24 | 75.00% | 37.50% |
| Continuity gate | 168 / 192 | 4 | 97.67% | 87.50% |

The new gate found all 48 windows touched by cross-window freezes. It missed the 24 shifts at 7% of one sampling interval and flagged four idle plateaus. The previous amplitude rule flagged all 24 low-amplitude, varying windows. The gate separates those cases from a stuck value, while an idle process that repeats a value looks like a freeze without context from the recorder.

## Observed trace

The frozen [2020 Mauna Loa extract](fixtures/noaa_mlo_daily_2020.csv) contains 336 daily atmospheric CO₂ means published by NOAA Global Monitoring Laboratory. The gate reported 30 calendar dates absent from the published series across 16 report windows. On a separate copy, an injected eight-day plateau triggered both expected windows, and one altered timestamp triggered the two adjacent cadence pairs.

This extract uses the November 25, 2026 snapshot of the NOAA GML [daily trend file](https://gml.noaa.gov/webdata/ccgg/trends/co2/co2_daily_mlo.txt). The [trend data citation instructions](https://gml.noaa.gov/ccgg/trends/data.html) credit Xin Lan (NOAA GML) and Ralph Keeling (Scripps Institution of Oceanography). NOAA's [daily measurement catalog](https://gml.noaa.gov/data/dataset.php?item=mlo-co2-observatory-daily) documents the underlying observations and CC0 dedication. The extract keeps the date and reported mole fraction in ppm. Run the command on the daily trend text file to reconstruct it.

```sh
awk 'BEGIN {print "day,co2_ppm"} $1 == "2020" && NF == 5 {printf "%04d-%02d-%02d,%s\n", $1, $2, $3, $5}' co2_daily_mlo.txt > noaa_mlo_daily_2020.csv
```

Frozen CSV SHA-256 `f458960e2621dd47547442cfbfd72a1d2532581c34726365d7292a555ac2eb2b`.
