"""Review two policies on the same cases and export a release decision."""

import argparse
from collections import defaultdict
import csv
from dataclasses import asdict, dataclass
import hashlib
from html import escape
import json
from pathlib import Path
from random import Random


FIELDS = ("case_id", "slice", "group", "expected", "baseline", "candidate")
MANUAL = "manual_review"


@dataclass(frozen=True)
class Case:
    case_id: str
    slice: str
    group: str
    expected: str
    baseline: str
    candidate: str


@dataclass(frozen=True)
class Policy:
    wrong_cost: int = 5
    review_cost: int = 1
    max_additional_reviews: int = 8
    max_new_errors_per_slice: int = 1
    min_slice_cases: int = 5


def read_cases(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        if tuple(reader.fieldnames or ()) != FIELDS:
            raise ValueError("expected columns " + ", ".join(FIELDS))
        rows = []
        seen = set()
        for row in reader:
            if None in row or any(not row[field] or not row[field].strip() for field in FIELDS):
                raise ValueError(f"line {reader.line_num} has a missing or extra value")
            case = Case(*(row[field].strip() for field in FIELDS))
            if case.case_id in seen:
                raise ValueError(f"duplicate case ID {case.case_id}")
            seen.add(case.case_id)
            rows.append(case)
    if not rows:
        raise ValueError("the comparison needs at least one case")
    return sorted(rows, key=lambda case: case.case_id)


def require_distinct_paths(*paths):
    paths = [path.resolve() for path in paths if path is not None]
    for position, first in enumerate(paths):
        for second in paths[position + 1:]:
            if first == second or (first.exists() and second.exists() and first.samefile(second)):
                raise ValueError("the input, JSON output and HTML output must use separate files")


def outcome_cost(expected, actual, policy):
    if actual == MANUAL:
        return policy.review_cost
    return policy.wrong_cost if actual != expected else 0


def count_outcomes(cases, field, policy):
    wrong_auto = 0
    manual = 0
    cost = 0
    for case in cases:
        actual = getattr(case, field)
        if actual == MANUAL:
            manual += 1
        elif actual != case.expected:
            wrong_auto += 1
        cost += outcome_cost(case.expected, actual, policy)
    return {"wrong_auto": wrong_auto, "manual": manual, "total_cost": cost}


def new_and_removed_errors(cases):
    introduced = []
    fixed = []
    for case in cases:
        baseline_wrong = case.baseline not in (case.expected, MANUAL)
        candidate_wrong = case.candidate not in (case.expected, MANUAL)
        if candidate_wrong and not baseline_wrong:
            introduced.append(case.case_id)
        if baseline_wrong and not candidate_wrong:
            fixed.append(case.case_id)
    return introduced, fixed


def cost_delta_interval(cases, policy):
    groups = defaultdict(list)
    for case in cases:
        delta = outcome_cost(case.expected, case.candidate, policy)
        delta -= outcome_cost(case.expected, case.baseline, policy)
        groups[case.group].append(delta)
    if len(groups) < 2:
        return None

    totals = [(sum(groups[key]), len(groups[key])) for key in sorted(groups)]
    rng = Random(726)
    means = []
    for _ in range(2000):
        samples = [totals[rng.randrange(len(totals))] for _ in totals]
        means.append(sum(total for total, _ in samples) / sum(count for _, count in samples))
    means.sort()
    return [round(means[49], 4), round(means[1949], 4)]


def gate_report(cases, policy):
    if policy.review_cost <= 0 or policy.wrong_cost <= policy.review_cost:
        raise ValueError("wrong cost must exceed the positive review cost")
    if min(policy.max_additional_reviews, policy.max_new_errors_per_slice) < 0 or policy.min_slice_cases < 1:
        raise ValueError("limits must be nonnegative and the minimum slice size must be positive")

    cases = sorted(cases, key=lambda case: case.case_id)
    if not cases or len({case.case_id for case in cases}) != len(cases):
        raise ValueError("a nonempty comparison with unique case IDs is required")
    cohort = [[case.case_id, case.slice, case.group, case.expected] for case in cases]
    digest = hashlib.sha256(json.dumps(cohort, separators=(",", ":")).encode("utf-8")).hexdigest()
    baseline = count_outcomes(cases, "baseline", policy)
    candidate = count_outcomes(cases, "candidate", policy)

    findings = []
    if candidate["total_cost"] > baseline["total_cost"]:
        findings.append("Estimated cost increased under the current weights.")
    if candidate["wrong_auto"] > baseline["wrong_auto"]:
        findings.append("Total wrong automatic decisions increased.")
    if candidate["manual"] - baseline["manual"] > policy.max_additional_reviews:
        findings.append("Additional manual reviews exceeded the queue budget.")

    by_slice = defaultdict(list)
    for case in cases:
        by_slice[case.slice].append(case)

    slices = {}
    for name, members in sorted(by_slice.items()):
        introduced, fixed = new_and_removed_errors(members)
        slices[name] = {
            "cases": len(members),
            "new_wrong": introduced,
            "removed_wrong": fixed,
        }
        if len(members) >= policy.min_slice_cases and len(introduced) > policy.max_new_errors_per_slice:
            findings.append(f"{name} exceeded the new-error budget.")

    estimated_delta = candidate["total_cost"] - baseline["total_cost"]
    return {
        "decision": "hold" if findings else "pass",
        "findings": findings,
        "cases": len(cases),
        "groups": len({case.group for case in cases}),
        "cohort_sha256": digest,
        "policy": asdict(policy),
        "baseline": baseline,
        "candidate": candidate,
        "paired_cost_delta": estimated_delta,
        "group_bootstrap_mean_delta_95pct": cost_delta_interval(cases, policy),
        "slices": slices,
    }


def html_report(report):
    findings = "".join(f"<li>{escape(finding)}</li>" for finding in report["findings"])
    if not findings:
        findings = "<li>Every configured limit passed.</li>"

    panels = []
    for name, values in report["slices"].items():
        added = ", ".join(values["new_wrong"]) or "None"
        removed = ", ".join(values["removed_wrong"]) or "None"
        panels.append(
            "<details><summary>"
            f"<strong>{escape(name)}</strong><span>{values['cases']} cases · "
            f"{len(values['new_wrong'])} new errors</span></summary>"
            f"<p>Introduced <code>{escape(added)}</code></p>"
            f"<p>Removed <code>{escape(removed)}</code></p></details>"
        )
    interval = report["group_bootstrap_mean_delta_95pct"]
    interval_text = f"{interval[0]:+.2f} to {interval[1]:+.2f}" if interval else "One scenario group"
    rows = ""
    for key, label in (("wrong_auto", "Wrong automatic decisions"), ("manual", "Manual reviews"),
                       ("total_cost", "Estimated cost points")):
        before, after = report["baseline"][key], report["candidate"][key]
        rows += f"<tr><th scope='row'>{label}</th><td>{before}</td><td>{after}</td><td>{after-before:+d}</td></tr>"

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Routing release review</title>
<style>
*{{box-sizing:border-box}} body{{margin:0;background:#f3f4f2;color:#192322;font:16px/1.5 Arial,sans-serif}}
main{{max-width:820px;margin:auto;padding:48px 22px 60px}}
h1{{font-size:clamp(2rem,6vw,3.4rem);line-height:1.05;letter-spacing:-.05em;margin:0 0 14px}}
h2{{font-size:1.14rem;margin:24px 0 10px}} p{{margin:6px 0 12px}}
section{{padding:16px 22px;background:white;border:1px solid #d8ddda;border-radius:10px;margin-top:22px}}
.result{{border-left:5px solid #356f61}}
.result.hold{{border-left-color:#98572b}} h2:first-child{{margin-top:0}}
ul{{margin:8px 0;padding-left:20px}}
table{{width:100%;border-collapse:collapse;text-align:right;font-variant-numeric:tabular-nums}}
th,td{{padding:10px 8px;border-bottom:1px solid #e5e7e5}}
th:first-child{{text-align:left}} th[scope=row]{{font-weight:normal}}
details{{padding:10px 0;border-top:1px solid #e1e5e3}}
summary{{cursor:pointer}} summary span{{float:right;color:#4b5956}}
code{{font-family:monospace;overflow-wrap:anywhere}} footer{{font-size:.86rem;color:#4b5956;margin-top:22px}}
@media(max-width:470px){{main{{padding:30px 13px}}section{{padding:14px}}th,td{{padding:8px 4px}}summary span{{float:none;display:block;margin-left:16px}}}}
</style>
</head>
<body><main>
<h1>Routing release review</h1>
<p>Baseline and candidate decisions on {report["cases"]} matched cases.</p>
<section class="result {report["decision"]}"><h2>Decision · {report["decision"].upper()}</h2><ul>{findings}</ul></section>
<section><h2>Matched outcomes</h2><table>
<thead><tr><th scope="col">Measure</th><th scope="col">Before</th><th scope="col">After</th><th scope="col">Change</th></tr></thead>
<tbody>{rows}</tbody></table>
<p>Mean cost change per case, 95% group bootstrap interval {interval_text}.</p></section>
<section><h2>Cases by slice</h2>{''.join(panels)}</section>
<footer>Cohort <code>{report["cohort_sha256"]}</code></footer>
</main></body></html>
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", type=Path)
    parser.add_argument("--output", type=Path, help="save JSON to a file")
    parser.add_argument("--html", type=Path, help="save an offline review page")
    parser.add_argument("--enforce", action="store_true", help="exit 1 when the decision is hold")
    parser.add_argument("--wrong-cost", type=int, default=5)
    parser.add_argument("--review-cost", type=int, default=1)
    parser.add_argument("--max-additional-reviews", type=int, default=8)
    parser.add_argument("--max-new-errors-per-slice", type=int, default=1)
    parser.add_argument("--min-slice-cases", type=int, default=5)
    args = parser.parse_args()

    policy = Policy(args.wrong_cost, args.review_cost, args.max_additional_reviews,
                    args.max_new_errors_per_slice, args.min_slice_cases)
    try:
        require_distinct_paths(args.cases, args.output, args.html)
        report = gate_report(read_cases(args.cases), policy)
        output = json.dumps(report, indent=2) + "\n"
        if args.output:
            args.output.write_text(output, encoding="utf-8")
        else:
            print(output, end="")
        if args.html:
            args.html.write_text(html_report(report), encoding="utf-8")
    except (OSError, UnicodeError, csv.Error, ValueError) as error:
        parser.error(str(error))
    return int(args.enforce and report["decision"] == "hold")


if __name__ == "__main__":
    raise SystemExit(main())
