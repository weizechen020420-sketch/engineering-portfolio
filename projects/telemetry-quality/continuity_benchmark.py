"""Score quality policies on continuous streams and audit a NOAA trace."""

import argparse
from collections import Counter, defaultdict
import csv
from dataclasses import asdict, replace
from datetime import date
import json
import math
from pathlib import Path
import random

from quality_gate import Policy, inspect_recording
from telemetry_quality import Sample, Settings, scan


SOURCE = Path(__file__).resolve().parent / "fixtures/noaa_mlo_daily_2020.csv"
DAY_MS = 86_400_000


def stress_streams(seed=7919, trials=24):
    """Generate interleaved recordings and a set of expected reasons per window."""
    rng = random.Random(seed)
    settings = Settings(width=32)
    width, period = settings.width, settings.period_ms
    rows = []
    truth = {}

    for trial in range(trials):
        sensor = f"probe-{trial:02d}"
        phase = rng.uniform(0, 2 * math.pi)
        rate = rng.uniform(0.16, 0.28)
        amplitude = rng.uniform(0.24, 0.64)
        samples = {}
        for index in range(12 * width):
            value = amplitude * math.sin(rate * index + phase) + rng.uniform(-0.03, 0.03)
            if index // width == 3:
                value *= 0.002
            time_ms = period * (index + rng.uniform(-0.015, 0.015))
            if index >= 4 * width:
                time_ms += period * 0.2
            samples[index] = Sample(sensor, index, time_ms, value)

        freeze_start = 2 * width - rng.randrange(3, 6)
        freeze_value = samples[freeze_start].value
        for index in range(freeze_start, freeze_start + rng.randrange(8, 12)):
            samples[index] = replace(samples[index], value=freeze_value)
        for index, shift in ((5 * width + 8, 0.20), (10 * width + 8, 0.07)):
            samples[index] = replace(samples[index], time_ms=samples[index].time_ms + period * shift)

        if trial % 6 == 0:
            # A real signal can stay unchanged when a process is idle.
            for index in range(7 * width + 4, 7 * width + 14):
                samples[index] = replace(samples[index], value=0.25)

        for index in range(6 * width + 4, 6 * width + 8):
            del samples[index]
        for index in range(9 * width - 3, 10 * width):
            del samples[index]
        clipped = 6 * width + 18
        samples[clipped] = replace(samples[clipped], value=settings.high)
        rows.append(samples[6 * width + 12])
        conflict = samples[6 * width + 16]
        rows.append(replace(conflict, value=-0.2))
        rows.extend(samples.values())

        labels = {
            1: {"flatline"},
            2: {"flatline"},
            4: {"irregular_timing"},
            5: {"irregular_timing"},
            6: {"missing_samples", "duplicate_samples", "conflicting_samples", "clipping"},
            8: {"missing_samples"},
            9: {"missing_samples"},
            10: {"irregular_timing"},
        }
        for bucket in range(12):
            truth[sensor, bucket * width] = labels.get(bucket, set())
    rng.shuffle(rows)
    return rows, settings, truth


def index_reasons(windows):
    return {(w.sensor, w.start_index): set(w.reasons) for w in windows}


def scores(truth, actual):
    if truth.keys() != actual.keys():
        raise ValueError("Expected and observed window keys differ.")
    faulty = sum(bool(reasons) for reasons in truth.values())
    detected = sum(bool(truth[key] and actual[key]) for key in truth)
    flagged = sum(bool(reasons) for reasons in actual.values())
    false_positive = flagged - detected
    by_reason = {}
    for name in sorted(set.union(set(), *truth.values(), *actual.values())):
        count = sum(name in truth[key] for key in truth)
        hit = sum(name in truth[key] and name in actual[key] for key in truth)
        false_alarm = sum(name not in truth[key] and name in actual[key] for key in truth)
        by_reason[name] = {"expected": count, "found": hit, "false_alarms": false_alarm}
    return {
        "faulty_windows": faulty,
        "true_positive_windows": detected,
        "false_negative_windows": faulty - detected,
        "false_positive_windows": false_positive,
        "true_negative_windows": len(truth) - faulty - false_positive,
        "precision": round(detected / flagged, 4) if flagged else None,
        "recall": round(detected / faulty, 4) if faulty else None,
        "by_reason": by_reason,
    }


def read_noaa(filename):
    observations = {}
    epoch = date(2020, 1, 1)
    with filename.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            day = date.fromisoformat(row["day"])
            value = float(row["co2_ppm"])
            index = (day - epoch).days
            if day.year != 2020 or index in observations or not math.isfinite(value):
                raise ValueError(f"Unexpected observation date or value at {day}.")
            observations[index] = Sample("NOAA-MLO", index, index * DAY_MS, value)
    if min(observations, default=-1) != 0 or max(observations, default=-1) != 365:
        raise ValueError("The fixture must cover the first and last days of 2020.")
    return observations


def audit_noaa(filename=SOURCE):
    observations = read_noaa(filename)
    settings = Settings(width=16, period_ms=DAY_MS, low=300, high=500)
    policy = Policy(partial_edges=True)
    before = inspect_recording(observations.values(), settings, policy)
    first_boundary = next(
        index for index in range(settings.width, 365, settings.width)
        if all(day in observations for day in range(index - 4, index + 4))
    )
    after_samples = dict(observations)
    freeze_value = after_samples[first_boundary - 4].value
    for index in range(first_boundary - 4, first_boundary + 4):
        after_samples[index] = replace(after_samples[index], value=freeze_value)
    index = next(
        idx for idx in range(settings.width * 6, 365)
        if idx % settings.width not in (0, settings.width - 1)
        and all(day in after_samples for day in range(idx - 1, idx + 2))
    )
    after_samples[index] = replace(after_samples[index], time_ms=index * DAY_MS + DAY_MS / 5)
    after = inspect_recording(after_samples.values(), settings, policy)
    new_clock_residuals = sum(len(finding.timings) for finding in after)
    flagged_after = index_reasons(finding.window for finding in after)
    expected_flatline = (first_boundary - settings.width, first_boundary)
    return {
        "source": "NOAA GML Mauna Loa daily CO2, calendar year 2020",
        "real_trace": {
            "rows": len(observations),
            "expected_days": sum(finding.window.expected for finding in before),
            "absent_dates": sum(finding.window.missing_samples for finding in before),
            "windows": len(before),
            "windows_with_absent_dates": sum(bool(finding.window.missing_samples) for finding in before),
            "other_windows_flagged": sum(
                bool(set(finding.window.reasons) - {"missing_samples"}) for finding in before
            ),
        },
        "injected_faults_on_trace_copy": {
            "plateau_sample_indices": [first_boundary - 4, first_boundary + 3],
            "expected_plateau_windows": list(expected_flatline),
            "observed_plateau_windows": [key[1] for key, reasons in flagged_after.items() if "flatline" in reasons],
            "timestamp_slip_sample_index": index,
            "affected_cadence_pairs": new_clock_residuals,
            "timing_pairs": [asdict(timing) for finding in after for timing in finding.timings],
        },
    }


def run(seed):
    samples, settings, truth = stress_streams(seed=seed)
    policy = Policy()
    baseline = index_reasons(scan(samples, settings))
    improved = index_reasons(finding.window for finding in inspect_recording(samples, settings, policy))
    return {
        "stress": {
            "seed": seed,
            "samples": len(samples),
            "windows": len(truth),
            "window_local_checks": scores(truth, baseline),
            "continuity_gate": scores(truth, improved),
        },
        "noaa": audit_noaa(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=7919)
    args = parser.parse_args()
    print(json.dumps(run(args.seed), indent=2))


if __name__ == "__main__":
    main()
