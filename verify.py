"""Run project tests and reproduce checked-in evidence."""

from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile


PROJECTS = Path(__file__).resolve().parent / "projects"


def run(project, *args, capture=False):
    return subprocess.run(
        [sys.executable, "-B", *args],
        cwd=PROJECTS / project,
        check=True,
        capture_output=capture,
    ).stdout


def verify_file(project, expected, actual):
    if actual != (PROJECTS / project / expected).read_bytes():
        raise SystemExit(f"{project}: output differs from {expected}")
    print(f"{project}: {expected} reproduced", flush=True)


def verify_routing(work):
    project = "support-routing-eval"
    smoke = work / "routing-smoke.json"
    benchmark = work / "routing-benchmark.json"
    decisions = work / "routing-decisions.csv"
    run(project, "router.py", "--output", str(smoke), capture=True)
    run(project, "benchmark.py", "--output", str(benchmark),
        "--decisions-csv", str(decisions), capture=True)
    verify_file(project, "results.json", smoke.read_bytes())
    verify_file(project, "benchmark-results.json", benchmark.read_bytes())
    verify_file(project, "decisions.csv", decisions.read_bytes())
    return decisions


def verify_review(work, decisions):
    project = "release-review"
    report = work / "review.json"
    html = work / "review.html"
    run(project, "release_review.py", str(decisions), "--output", str(report), "--html", str(html))
    verify_file(project, "example.json", report.read_bytes())
    verify_file(project, "example.html", html.read_bytes())


def verify_retrieval(work):
    project = "document-retrieval-eval"
    output = work / "retrieval-results.json"
    run(project, "retrieval.py", "--output", str(output), capture=True)
    verify_file(project, "results.json", output.read_bytes())


def main():
    if sqlite3.sqlite_version_info < (3, 33, 0):
        raise SystemExit(f"SQLite 3.33 or later is required. Found {sqlite3.sqlite_version}.")
    for project in sorted(PROJECTS.iterdir()):
        if not (project / "README.md").is_file():
            continue
        print(project.name, flush=True)
        arguments = ("-s", "tests") if (project / "tests").is_dir() else ()
        run(project.name, "-m", "unittest", "discover", *arguments)

    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        decisions = verify_routing(work)
        verify_review(work, decisions)
        verify_retrieval(work)

    shipments = "event-reconciliation"
    verify_file(shipments, "fixtures/demo-result.json", run(shipments, "reconcile.py", "demo", capture=True))
    verify_file(shipments, "fixtures/concurrent-replay-result.json",
                run(shipments, "concurrent_replay.py", capture=True))

    ledger = "order-ledger-audit"
    verify_file(ledger, "fixtures/audit-result.json", run(
        ledger, "audit.py", "fixtures/orders.synthetic.csv", "fixtures/settlements.synthetic.csv",
        capture=True,
    ))
    verify_file(ledger, "fixtures/benchmark-result.json", run(ledger, "benchmark.py", capture=True))

    funnel = "product-funnel-analysis"
    verify_file(funnel, "fixtures/mix-shift-result.json", run(funnel, "mix_shift.py", capture=True))

    telemetry = "telemetry-quality"
    for split in ("heldout", "stress"):
        verify_file(telemetry, f"benchmark-{split}.json", run(
            telemetry, "benchmark.py", "--split", split, capture=True,
        ))
    verify_file(telemetry, "continuity-result.json", run(telemetry, "continuity_benchmark.py", capture=True))


if __name__ == "__main__":
    main()
