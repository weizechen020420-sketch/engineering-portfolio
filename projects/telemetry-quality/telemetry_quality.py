"""Review fixed-width windows from indexed sensor recordings."""

import argparse
import csv
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
import json
from math import isfinite
from pathlib import Path
from typing import Iterable, List, Tuple


@dataclass(frozen=True)
class Sample:
    sensor: str
    index: int
    time_ms: float
    value: float


@dataclass(frozen=True)
class Settings:
    width: int = 64
    period_ms: float = 10.0
    low: float = -1.0
    high: float = 1.0

    def __post_init__(self):
        if self.width < 8:
            raise ValueError("Window width must be at least 8 samples.")
        if not all(isfinite(value) for value in (self.period_ms, self.low, self.high)):
            raise ValueError("Period and sensor limits must be finite.")
        if self.period_ms <= 0 or self.low >= self.high:
            raise ValueError("Use a positive period and increasing sensor limits.")


@dataclass(frozen=True)
class WindowReport:
    sensor: str
    start_index: int
    expected: int
    observed: int
    duplicate_samples: int
    conflicting_indices: int
    missing_samples: int
    timing_errors: int
    clipping_samples: int
    value_span: float
    reasons: Tuple[str, ...]


def read_samples(filename: Path) -> Iterable[Sample]:
    required = {"sensor", "index", "time_ms", "value"}
    with filename.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if not required.issubset(reader.fieldnames or []):
            raise ValueError("CSV requires sensor,index,time_ms,value.")
        for line_number, row in enumerate(reader, start=2):
            try:
                sample = Sample(
                    row["sensor"].strip(),
                    int(row["index"]),
                    float(row["time_ms"]),
                    float(row["value"]),
                )
                if not sample.sensor or sample.index < 0:
                    raise ValueError
                if not isfinite(sample.time_ms) or not isfinite(sample.value):
                    raise ValueError
            except (TypeError, ValueError, AttributeError):
                raise ValueError(f"Invalid sample on CSV line {line_number}.") from None
            yield sample


def inspect_window(
    sensor: str, start_index: int, rows: List[Sample], settings: Settings
) -> WindowReport:
    observations = defaultdict(set)
    for sample in rows:
        observations[sample.index].add((sample.time_ms, sample.value))

    observed = len(observations)
    duplicate = len(rows) - observed
    conflicts = sum(len(payloads) > 1 for payloads in observations.values())
    missing = settings.width - observed
    value_span = 0.0
    clipping = 0
    timing = 0

    if rows:
        low = min(sample.value for sample in rows)
        high = max(sample.value for sample in rows)
        value_span = high - low
        clipping = sum(
            any(value <= settings.low or value >= settings.high for _, value in payloads)
            for payloads in observations.values()
        )
        earliest = [
            (index, min(time_ms for time_ms, _ in observations[index]))
            for index in sorted(observations)
        ]
        timing = sum(
            abs((right_time - left_time) -
                settings.period_ms * (right_index - left_index)) >
            settings.period_ms * 0.25
            for (left_index, left_time), (right_index, right_time) in zip(earliest, earliest[1:])
        )

    scale = settings.high - settings.low
    reasons = []
    if missing:
        reasons.append("missing_samples")
    if duplicate:
        reasons.append("duplicate_samples")
    if conflicts:
        reasons.append("conflicting_samples")
    if timing:
        reasons.append("irregular_timing")
    if clipping:
        reasons.append("clipping")
    if observed >= settings.width // 2 and value_span < scale * 0.005:
        reasons.append("flatline")

    return WindowReport(
        sensor, start_index, settings.width, observed, duplicate, conflicts, missing,
        timing, clipping, round(value_span, 6), tuple(reasons),
    )


def scan(samples: Iterable[Sample], settings: Settings) -> List[WindowReport]:
    buckets = defaultdict(lambda: defaultdict(list))
    for sample in samples:
        buckets[sample.sensor][sample.index // settings.width].append(sample)
    reports = []
    for sensor, windows in sorted(buckets.items()):
        first, last = min(windows), max(windows)
        if last - first >= 100_000:
            raise ValueError(f"Window span for {sensor!r} exceeds 100,000 windows.")
        for bucket in range(first, last + 1):
            reports.append(
                inspect_window(sensor, bucket * settings.width, windows.get(bucket, []), settings)
            )
    return reports


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recording", type=Path)
    parser.add_argument("--window", type=int, default=64)
    parser.add_argument("--period-ms", type=float, default=10.0)
    parser.add_argument("--low", type=float, default=-1.0)
    parser.add_argument("--high", type=float, default=1.0)
    args = parser.parse_args()

    try:
        settings = Settings(args.window, args.period_ms, args.low, args.high)
        windows = scan(read_samples(args.recording), settings)
    except (OSError, ValueError) as error:
        parser.error(str(error))

    flagged = [window for window in windows if window.reasons]
    print(json.dumps({
        "windows": len(windows),
        "flagged": len(flagged),
        "counts": dict(Counter(reason for window in flagged for reason in window.reasons)),
        "findings": [asdict(window) for window in flagged],
    }, indent=2))


if __name__ == "__main__":
    main()
