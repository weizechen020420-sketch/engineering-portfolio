"""Create a mixed-market example and replay two published-data cutoffs."""

import argparse
import csv
import json
from pathlib import Path
from random import Random
import tempfile

from funnel import FIELDS, analyze


START = "2027-01-01T00:00:00Z"
END = "2027-01-02T00:00:00Z"
FIRST_CUTOFF = "2027-01-03T00:00:00Z"
LATER_CUTOFF = "2027-01-05T00:00:00Z"
EXPOSURE = "2027-01-01T12:00:00Z"
ACTIVATION = "2027-01-01T13:00:00Z"
CONVERSION = "2027-01-01T14:00:00Z"
LATE = "2027-01-04T00:00:00Z"


def generate(path, seed=2027):
    rows = []
    for arm, market, units, converted, late in (
        ("A", "APAC", 80, 60, 2), ("A", "EMEA", 20, 4, 0),
        ("B", "APAC", 20, 16, 0), ("B", "EMEA", 80, 20, 2),
    ):
        for number in range(units):
            unit = f"{arm}-{market}-{number:02d}"
            rows.append((f"{unit}-x", unit, "exposure", EXPOSURE, EXPOSURE, arm, market))
            if number < converted or number % 3:
                rows.append((f"{unit}-a", unit, "activation", ACTIVATION, ACTIVATION, "", ""))
            if number < converted:
                visible = LATE if number < late else CONVERSION
                rows.append((f"{unit}-c", unit, "conversion", CONVERSION, visible, "", ""))

    rows.extend((
        ("A-APAC-00-a", "A-APAC-00", "activation", ACTIVATION, ACTIVATION, "", ""),
        ("crossover", "A-APAC-00", "exposure", ACTIVATION, ACTIVATION, "B", "APAC"),
        ("different-payload", "A-APAC-79", "conversion", CONVERSION, CONVERSION, "", ""),
        ("different-payload", "A-APAC-79", "activation", CONVERSION, CONVERSION, "", ""),
        ("old-x", "prior-exposure", "exposure", "2026-12-31T12:00:00Z", START, "A", "APAC"),
        ("new-x", "prior-exposure", "exposure", EXPOSURE, EXPOSURE, "B", "APAC"),
    ))
    Random(seed).shuffle(rows)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(FIELDS)
        writer.writerows(rows)


def simulate(path, seed=2027):
    generate(path, seed)
    return {
        "source": "authored synthetic product events",
        "seed": seed,
        "first_cutoff": analyze(path, START, END, FIRST_CUTOFF, audit_unit="A-APAC-00"),
        "later_cutoff": analyze(path, START, END, LATER_CUTOFF, audit_unit="A-APAC-00"),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--events", type=Path, help="write the generated events to this file")
    args = parser.parse_args()
    if args.events:
        result = simulate(args.events)
    else:
        with tempfile.TemporaryDirectory() as directory:
            result = simulate(Path(directory) / "events.csv")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
