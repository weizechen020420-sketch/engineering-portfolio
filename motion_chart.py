"""Render Motion Relay's held-out delivery comparison using standard Python."""

import argparse
import json
from pathlib import Path
import re
import sys

INK = "#103741"
TEAL = "#00675f"
MUTED = "#43616a"
ORANGE = "#ff892e"
PAPER = "#fbf8ef"
TRACK = "#dce4de"
ROWS = (("review_on_time", "Review requests"),
        ("correct_on_time", "Correct auto-labels"))


def comparison(directory):
    run = json.loads((directory / "pipeline.json").read_bytes())
    metrics = json.loads((directory / "metrics.json").read_bytes())
    total = metrics["recordings"]
    accepted = metrics["selective"]["accepted"]
    for field in ("total", "participants", "batches", "batch_size", "last_batch", "deadline_s"):
        if type(run[field]) is not int or run[field] < 1:
            raise ValueError(f"Expected a positive integer for {field}")
    if (run["synthetic_link"] is not True or run["schema"] != 1
            or run["source_sha256"] != metrics["source"]["sha256"]
            or run["total"] != total or run["participants"] != metrics["participants"]
            or run["threshold"] != metrics["selective"]["threshold"]
            or run["review_total"] != total - accepted
            or (run["batches"] - 1) * run["batch_size"] + run["last_batch"] != total):
        raise ValueError("Pipeline and evaluation must describe the same synthetic-link replay")
    outage, = [case for case in run["cases"] if case["id"] == "outage"]
    duration = re.fullmatch(r"Offline for ([1-9][0-9]*) seconds", outage["title"])
    if duration is None:
        raise ValueError("Missing outage duration")
    for policy in ("fifo", "priority"):
        counts = outage[policy]
        # Duplicate deliveries are a separate counter, not new predictions.
        outcomes = [counts[k] for k in ("review_on_time", "correct_on_time",
                                        "wrong_on_time", "late", "missing")]
        if (any(type(n) is not int or n < 0 for n in outcomes) or sum(outcomes) != total
                or counts["review_on_time"] > total - accepted
                or counts["correct_on_time"] + counts["wrong_on_time"] > accepted):
            raise ValueError(f"Inconsistent {policy} delivery counts")
    rows = [(title, outage["fifo"][key], outage["priority"][key]) for key, title in ROWS]
    return run, int(duration.group(1)), rows


def chart(directory):
    run, seconds, rows = comparison(directory)
    title = f'{run["total"]} held-out decisions · Simulated {seconds} s outage'
    subtitle = f'{run["participants"]} people  ·  {run["batches"]} batches  ·  One outage per batch'
    deadline = run["deadline_s"]
    description = f"Deliveries within {deadline} seconds, FIFO versus review first. " + " ".join(
        f"{label} {a} to {b} ({b - a:+d})." for label, a, b in rows)
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1120" height="360" '
        'viewBox="0 0 1120 360" role="img" aria-labelledby="title desc">',
        f'<title id="title">Motion Relay · {title}</title>',
        f'<desc id="desc">{subtitle}. {description}</desc>',
        f'<rect width="1120" height="360" fill="{PAPER}" rx="18"/>',
        '<g font-family="Arial, Helvetica, sans-serif">',
        f'<path d="M38 38h11l7-12 9 22 7-13 5 3h11" fill="none" stroke="{ORANGE}" '
        'stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/>',
    ]

    def text(x, y, content, size, color=INK, anchor="start", weight=700):
        svg.append(f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-size="{size}" '
                   f'font-weight="{weight}" fill="{color}">{content}</text>')

    text(104, 44, "MOTION RELAY", 19, TEAL)
    text(278, 44, "WRIST ACTIVITY", 19, MUTED, weight=400)
    text(1082, 44, subtitle, 20, MUTED, "end", 400)
    text(38, 98, title, 38)
    svg.append(f'<path d="M38 121H1082 M38 251H1082" stroke="{TRACK}" stroke-width="2"/>')
    text(38, 157, f"DELIVERED WITHIN {deadline} S", 18, MUTED)
    for x, label in ((480, "FIFO"), (745, "REVIEW FIRST"), (1000, "CHANGE")):
        text(x, 157, label, 18, MUTED, "middle")

    # Both columns share a zero baseline and the same maximum.
    scale = max(1, *(max(a, b) for _, a, b in rows))
    for y, (label, before, after) in zip((218, 306), rows):
        text(38, y, label, 29)
        for x, count, color in ((480, before, MUTED), (745, after, TEAL)):
            text(x, y, count, 43, color, "middle")
            for width, fill in ((192, TRACK), (192 * count / scale, color)):
                svg.append(f'<rect x="{x - 96}" y="{y + 10}" width="{width:.2f}" '
                           f'height="7" rx="3.5" fill="{fill}"/>')
        svg.append(f'<path d="M599 {y - 14}h27m-9 -9 9 9-9 9" stroke="{MUTED}" '
                   'stroke-width="3" stroke-linecap="round" stroke-linejoin="round" fill="none"/>')
        change = after - before
        background, foreground = (TEAL, PAPER) if change >= 0 else (ORANGE, INK)
        svg.append(f'<rect x="925" y="{y - 44}" width="150" height="62" rx="10" '
                   f'fill="{background}"/>')
        text(1000, y, f"{change:+d}".replace("-", "−"), 39, foreground, "middle")
    return "\n".join([*svg, "</g></svg>", ""]).encode("utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="Motion Relay repository")
    parser.add_argument("--check", action="store_true", help="Compare with motion.svg")
    args = parser.parse_args()
    try:
        result = chart(args.directory)
        if args.check:
            if result != Path(__file__).with_name("motion.svg").read_bytes():
                parser.error("motion.svg differs from the evaluation")
            print("PASS | motion.svg reproduced from pipeline.json and metrics.json")
        else:
            sys.stdout.buffer.write(result)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
