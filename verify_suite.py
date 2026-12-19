"""Reproduce seven sibling Python repositories offline. Use only trusted checkouts."""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory

# Minimum test discovery counts for these seven source trees.
MIN_TESTS = {
    "engineering-portfolio": 134, "device-evidence-lab": 75, "ai-release-eval": 56,
    "packetledger": 30, "scopebench": 36, "tooltrace": 48, "liftcheck": 50,
}
EVIDENCE = {
    "packetledger": ("samples.jsonl", "index.html", "coverage.svg"),
    "scopebench": ("results.json", "index.html"),
    "tooltrace": ("report.json", "index.html", "overview.svg"),
    "liftcheck": ("early.csv", "knowledge.csv", "skew.csv", "metrics.csv",
                  "report.json", "early.svg", "index.html", "review.json", "release.html"),
}


def execute(project, *args, expected=0):
    proc = subprocess.run([sys.executable, "-B", *args], cwd=project,
                          capture_output=True, timeout=240)
    if proc.returncode != expected:
        detail = (proc.stdout + proc.stderr)[-1800:].decode("utf-8", "replace")
        raise ValueError(f"{project.name} {args[0]} exited {proc.returncode}, "
                         f"expected {expected}\n{detail}")
    return proc


def count_tests(stderr, minimum):
    counts = re.findall(rb"^Ran (\d+) tests? in ", stderr, re.M)
    if (sum(map(int, counts)) < minimum or len(re.findall(rb"^OK\r?$", stderr, re.M))
            != len(counts)):
        raise ValueError("Incomplete test discovery, skips or unexpected test result")
    return sum(map(int, counts))


def match(source, relative, data):
    reference = (source / relative).read_bytes()
    if data != reference:
        raise ValueError(f"{source.name}/{relative} differs from the saved output "
                         f"(rebuilt SHA-256 {sha256(data).hexdigest()})")


# Python versions can differ by a few units in the last place in hypot
# and variance. Limit tolerance to interval endpoints, never decisions or counts.
BOUND = re.compile(rb'("(?:lo|hi)": )(-?\d+\.\d+(?:e[+-]?\d+)?)')


def close_bounds(reference, rebuilt, filename):
    if filename == "metrics.csv":
        left, right = (list(csv.reader(data.decode().splitlines())) for data in (reference, rebuilt))
        if not left or not right or left[0] != right[0] or len(left) != len(right):
            return False
        for col in ("lo", "hi"):
            i = left[0].index(col)
            for a, b in zip(left[1:], right[1:]):
                if i >= min(len(a), len(b)) or not abs(float(a[i]) - float(b[i])) <= 1e-14:
                    return False
                b[i] = a[i]
        return left == right
    if filename not in ("index.html", "release.html", "report.json", "review.json"):
        return False
    original = BOUND.findall(reference)
    current = BOUND.findall(rebuilt)
    if not original or len(original) != len(current):
        return False
    if any(not abs(float(a[1]) - float(b[1])) <= 1e-14 for a, b in zip(original, current)):
        return False
    return BOUND.sub(rb'\1#', reference) == BOUND.sub(rb'\1#', rebuilt)


def verify(project, strict_bytes=False):
    numeric_matches = []
    name = project.name
    if name not in EVIDENCE:
        result = execute(project, "verify.py")
        if name == "engineering-portfolio":
            files = result.stdout.count(b" reproduced")
            if files != 14:
                raise ValueError("Expected all 14 project files to be reproduced")
        else:
            match(project, "Results.md", result.stdout)
            files = 1
    else:
        result = execute(project, "-m", "unittest", "discover")
        out = project / "build"
        out.mkdir()
        if name == "packetledger":
            execute(project, "packetledger.py", "demo", "--out", out, "--check", expected=1)
            # The drawing command uses a fixed output name. Run it in a fresh directory.
            shutil.copy(project / "coverage_figure.py", out)
            (out / "build").mkdir()
            shutil.copy(out / "report.json", out / "build")
            execute(out, "coverage_figure.py")
        elif name == "scopebench":
            execute(project, "scopebench.py", "--out", out, "--strict", expected=1)
        elif name == "tooltrace":
            execute(project, "tooltrace.py", "traces.jsonl", "--policy", "policy.json",
                    "--baseline", "baseline.jsonl", "--json", out / "report.json",
                    "--check", expected=1)
            execute(project, "viewer.py", out / "report.json", "--output", out / "index.html",
                    "--overview", out / "overview.svg")
        else:
            execute(project, "liftcheck.py", "demo", "--out", out)
            execute(project, "review.py", "--root", project.parent, "--out", out, expected=1)
            report = json.loads((out / "review.json").read_bytes())
            if report["decision"] != "BLOCK" or sum(
                    len(c["reasons"]) for c in report["checks"].values()) != 6:
                raise ValueError("The joint example must reproduce six release blockers")
        for relative in EVIDENCE[name]:
            rebuilt = (out / relative).read_bytes()
            reference = (project / relative).read_bytes()
            if (not strict_bytes and name == "liftcheck" and reference != rebuilt
                    and close_bounds(reference, rebuilt, relative)):
                numeric_matches.append(relative)
            else:
                match(project, relative, rebuilt)
        files = len(EVIDENCE[name])
    return {"tests": count_tests(result.stderr, MIN_TESTS[name]), "matched_files": files,
            "numeric_matches": numeric_matches}


def stage(root, temp):
    # Accept git clone directory names and GitHub's unmodified ZIP directory names.
    for name in MIN_TESTS:
        choices = [root / n for n in (name, name + "-main") if (root / n).is_dir()]
        if len(choices) != 1:
            raise ValueError(f"Expected exactly one sibling named {name} or {name}-main")
        shutil.copytree(choices[0], temp / name, ignore=shutil.ignore_patterns(
            ".git", ".venv", "venv", "__pycache__", "build", ".DS_Store", "*.pyc"))


def run(root, strict_bytes=False):
    with TemporaryDirectory() as directory:
        temp = Path(directory)
        stage(root, temp)
        results = {}
        for name in MIN_TESTS:
            print(f"Checking {name}", file=sys.stderr, flush=True)
            results[name] = verify(temp / name, strict_bytes)
    return {"repositories": results, "tests": sum(v["tests"] for v in results.values()),
            "matched_files": sum(v["matched_files"] for v in results.values()),
            "release_example": {"decision": "BLOCK", "reasons": 6}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent,
                        help="Parent of seven trusted source directories")
    parser.add_argument("--strict-bytes", action="store_true",
                        help="Require identical LiftCheck interval endpoints too")
    args = parser.parse_args()
    if sys.version_info < (3, 10) or sqlite3.sqlite_version_info < (3, 33):
        parser.error("Use Python 3.10+ with SQLite 3.33+")
    try:
        print(json.dumps(run(args.root.resolve(), args.strict_bytes), indent=2))
    except (ValueError, OSError, KeyError, subprocess.SubprocessError) as exc:
        sys.exit(f"Verification failed: {exc}")
