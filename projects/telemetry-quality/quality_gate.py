"""Apply a continuity-aware quality gate to indexed sensor recordings."""

import argparse
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, replace
import json
from math import isfinite
from pathlib import Path
from typing import Tuple

from telemetry_quality import Settings, WindowReport, read_samples, scan


@dataclass(frozen=True)
class Policy:
    cadence_tolerance: float = 0.15
    repeat_samples: int = 8
    partial_edges: bool = False

    def __post_init__(self):
        if not isfinite(self.cadence_tolerance) or not 0 < self.cadence_tolerance < 1:
            raise ValueError("Cadence tolerance must be a fraction between 0 and 1.")
        if self.repeat_samples < 2:
            raise ValueError("A plateau must span at least two samples.")


@dataclass(frozen=True)
class TimingEvent:
    previous_index: int
    index: int
    error_ms: float


@dataclass(frozen=True)
class Plateau:
    first_index: int
    last_index: int
    value: float


@dataclass(frozen=True)
class Finding:
    window: WindowReport
    timings: Tuple[TimingEvent, ...]
    plateaus: Tuple[Plateau, ...]


def detect_continuity(observations, settings, policy):
    """Find cadence deviations and repeated runs on one complete stream."""
    timings = defaultdict(list)
    plateaus = defaultdict(list)
    last_index, last_time = None, None
    first_repeat, repeat_value = None, None

    def record_plateau(first, last, value):
        if first is None or last - first + 1 < policy.repeat_samples:
            return
        evidence = Plateau(first, last, value)
        for bucket in range(first // settings.width, last // settings.width + 1):
            plateaus[bucket].append(evidence)

    for index, payloads in sorted(observations.items()):
        time_ms = min(time_ms for time_ms, _ in payloads)
        if last_index is not None:
            expected = settings.period_ms * (index - last_index)
            error = time_ms - last_time - expected
            if abs(error) > settings.period_ms * policy.cadence_tolerance:
                timings[index // settings.width].append(TimingEvent(last_index, index, error))

        value = next(iter(payloads))[1] if len(payloads) == 1 else None
        usable = value is not None and settings.low < value < settings.high
        continuing = (
            usable and first_repeat is not None and index == last_index + 1
            and value == repeat_value
        )
        if not continuing:
            record_plateau(first_repeat, last_index, repeat_value)
            first_repeat = index if usable else None
            repeat_value = value if usable else None
        last_index, last_time = index, time_ms

    record_plateau(first_repeat, last_index, repeat_value)
    return timings, plateaus


def inspect_recording(samples, settings, policy):
    rows = list(samples)
    windows = scan(rows, settings)
    streams = defaultdict(lambda: defaultdict(set))
    for row in rows:
        streams[row.sensor][row.index].add((row.time_ms, row.value))
    before_after = {
        sensor: (min(observations), max(observations))
        for sensor, observations in streams.items()
    }
    continuity = {
        sensor: detect_continuity(observations, settings, policy)
        for sensor, observations in streams.items()
    }

    findings = []
    for window in windows:
        bucket = window.start_index // settings.width
        timings, plateaus = continuity[window.sensor]
        window_timings = tuple(timings.get(bucket, ()))
        window_plateaus = tuple(plateaus.get(bucket, ()))
        expected = window.expected
        if policy.partial_edges:
            first, last = before_after[window.sensor]
            end = min(window.start_index + settings.width - 1, last)
            start = max(window.start_index, first)
            expected = end - start + 1
        missing = expected - window.observed
        reasons = []
        if missing:
            reasons.append("missing_samples")
        if window.duplicate_samples:
            reasons.append("duplicate_samples")
        if window.conflicting_indices:
            reasons.append("conflicting_samples")
        if window_timings:
            reasons.append("irregular_timing")
        if window.clipping_samples:
            reasons.append("clipping")
        if window_plateaus:
            reasons.append("flatline")
        updated = replace(
            window, expected=expected, missing_samples=missing,
            timing_errors=len(window_timings), reasons=tuple(reasons),
        )
        findings.append(Finding(updated, window_timings, window_plateaus))
    return findings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recording", type=Path)
    parser.add_argument("--window", type=int, default=64)
    parser.add_argument("--period-ms", type=float, default=10.0)
    parser.add_argument("--low", type=float, default=-1.0)
    parser.add_argument("--high", type=float, default=1.0)
    parser.add_argument("--cadence-tolerance", type=float, default=0.15)
    parser.add_argument("--repeat-samples", type=int, default=8)
    parser.add_argument("--partial-edges", action="store_true")
    parser.add_argument("--max-flagged", type=int)
    args = parser.parse_args()
    if args.max_flagged is not None and args.max_flagged < 0:
        parser.error("Flagged-window limit must be nonnegative.")

    try:
        settings = Settings(args.window, args.period_ms, args.low, args.high)
        policy = Policy(args.cadence_tolerance, args.repeat_samples, args.partial_edges)
        results = inspect_recording(read_samples(args.recording), settings, policy)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    if not results:
        parser.error("Recording contains no samples.")
    findings = [finding for finding in results if finding.window.reasons]
    print(json.dumps({
        "windows": len(results),
        "flagged": len(findings),
        "counts": dict(Counter(reason for f in findings for reason in f.window.reasons)),
        "findings": [asdict(finding) for finding in findings],
    }, indent=2))
    return 3 if args.max_flagged is not None and len(findings) > args.max_flagged else 0


if __name__ == "__main__":
    raise SystemExit(main())
