"""Generate and score a controlled sensor-logging benchmark."""

import argparse
import csv
from collections import Counter, defaultdict
from dataclasses import asdict, replace
import json
import math
from pathlib import Path
import random

from telemetry_quality import Sample, Settings, scan


SCENARIOS = (
    "clean",
    "missing_samples",
    "duplicate_samples",
    "irregular_timing",
    "clipping",
    "flatline",
)


def recording(seed, settings, repetitions=16, stress=False):
    rng = random.Random(seed)
    rows = []
    labels = {}
    for scenario in SCENARIOS:
        for trial in range(repetitions):
            sensor = f"{scenario}-{trial:02d}"
            amplitude = rng.uniform(0.14, 0.58)
            rate = rng.uniform(0.06, 0.28)
            phase = rng.uniform(0, 2 * math.pi)
            defect_at = rng.randrange(8, settings.width - 8)
            window = [
                Sample(
                    sensor,
                    index,
                    index * settings.period_ms + rng.uniform(-0.05, 0.05),
                    amplitude * math.sin(rate * index + phase) + rng.uniform(-0.035, 0.035),
                )
                for index in range(settings.width)
            ]

            if stress and scenario == "clean" and trial % 4 == 0:
                window = [replace(sample, value=sample.value * 0.004) for sample in window]

            if scenario == "missing_samples":
                del window[defect_at:defect_at + rng.randrange(1, 5)]
            if scenario == "duplicate_samples":
                window.append(replace(window[defect_at], time_ms=window[defect_at].time_ms + 0.03))
            if scenario == "irregular_timing":
                sample = window[defect_at]
                offset = 0.18 if stress and trial % 2 == 0 else 0.7
                window[defect_at] = replace(sample, time_ms=sample.time_ms + settings.period_ms * offset)
            if scenario == "clipping":
                for index in range(defect_at, defect_at + 4):
                    window[index] = replace(window[index], value=settings.high)
            if scenario == "flatline":
                stuck_value = window[0].value
                if stress and trial % 2 == 0:
                    for index in range(defect_at, defect_at + 8):
                        window[index] = replace(window[index], value=stuck_value)
                else:
                    window = [replace(sample, value=stuck_value) for sample in window]

            labels[sensor] = scenario
            rows.extend(window)

    rng.shuffle(rows)
    return rows, labels


def baseline(rows, settings):
    by_sensor = defaultdict(list)
    for sample in rows:
        by_sensor[sample.sensor].append(sample)
    return {
        sensor: any(sample.value <= settings.low or sample.value >= settings.high for sample in samples)
        for sensor, samples in by_sensor.items()
    }


def confusion(expected, actual):
    return ("true" if expected == actual else "false") + ("_positive" if actual else "_negative")


def evaluate(rows, labels, settings):
    reports = {report.sensor: report for report in scan(rows, settings)}
    methods = {
        "range_only": baseline(rows, settings),
        "window_checks": {sensor: bool(report.reasons) for sensor, report in reports.items()},
    }
    metrics = {}
    for method, outcomes in methods.items():
        counts = Counter(confusion(label != "clean", outcomes[sensor]) for sensor, label in labels.items())
        true_positive = counts["true_positive"]
        false_positive = counts["false_positive"]
        false_negative = counts["false_negative"]
        metrics[method] = {
            "true_positive": true_positive,
            "false_positive": false_positive,
            "true_negative": counts["true_negative"],
            "false_negative": false_negative,
            "precision": round(true_positive / max(true_positive + false_positive, 1), 3),
            "recall": round(true_positive / max(true_positive + false_negative, 1), 3),
            "detected_by_scenario": {
                scenario: sum(outcomes[sensor] for sensor, label in labels.items() if label == scenario)
                for scenario in SCENARIOS
            },
        }
    metrics["matching_reason"] = {
        scenario: sum(
            scenario in reports[sensor].reasons for sensor, label in labels.items() if label == scenario
        )
        for scenario in SCENARIOS if scenario != "clean"
    }
    return metrics


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("development", "heldout", "stress"), default="heldout")
    parser.add_argument("--csv", type=Path)
    args = parser.parse_args()
    seed = {"development": 17, "heldout": 2027, "stress": 4113}[args.split]
    settings = Settings()
    rows, labels = recording(seed, settings, stress=args.split == "stress")
    if args.csv:
        with args.csv.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=("sensor", "index", "time_ms", "value"))
            writer.writeheader()
            writer.writerows(asdict(row) for row in rows)

    print(json.dumps({
        "generator": "controlled synthetic recordings",
        "split": args.split,
        "seed": seed,
        "samples": len(rows),
        "windows": len(labels),
        "windows_per_scenario": len(labels) // len(SCENARIOS),
        "methods": evaluate(rows, labels, settings),
    }, indent=2))


if __name__ == "__main__":
    main()
