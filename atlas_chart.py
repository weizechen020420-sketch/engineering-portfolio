"""Render the regional incident comparison from a Service Atlas replay."""
import argparse
from datetime import datetime, timedelta
from html import escape
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
REGIONS = ("APAC", "EMEA", "AMER")
POLICIES = ("primary", "fallback", "checked")
INDEX = 5  # The sixth sliding window covers minutes 25–40.
TEXT, SOFT = "#f3f8ff", "#b9cce3"
PASS, FAIL = "#79ebc8", "#ffad7e"


def validate(v):
    for key in ("requests", "missed", "valid", "last_missed", "last_requests"):
        if type(v[key]) is not int or v[key] < 0:
            raise ValueError("expected non-negative integer counts")
    n, misses, valid = v["requests"], v["missed"], v["valid"]
    latest, bad = v["last_requests"], v["last_missed"]
    good = n - misses
    if (good <= 0 or valid > good or not 0 < latest <= n
            or bad > min(latest, misses) or latest - bad > good):
        raise ValueError("inconsistent counts or no on-time replies")
    timely = 100 * good >= 99 * n
    accurate = 200 * valid >= 199 * good
    if (v["remaining"] != n // 100 - misses or v["quality_ok"] is not accurate
            or v["alert"] is not (not timely and 100 * bad > 2 * latest)):
        raise ValueError("saved decision differs from counts")
    return (100 * good / n, timely), (100 * valid / good, accurate)


def evidence(d):
    if d["schema"] != 1:
        raise ValueError("unsupported replay format")
    start = datetime.strptime(d["start"], "%Y-%m-%dT%H:%MZ") + timedelta(minutes=5*INDEX)
    end = start + timedelta(minutes=15)
    regions = d["regions"]
    selected = {}
    for policy in POLICIES:
        for region in ("Global",) + REGIONS:
            series = regions[region][policy]
            if len(series) != 10:
                raise ValueError("incomplete replay")
            v = series[INDEX]
            selected[region, policy] = validate(v)
            if v["requests"] != regions[region]["primary"][INDEX]["requests"]:
                raise ValueError("changed request denominator")
        for field in ("requests", "missed", "valid", "last_requests", "last_missed"):
            total = sum(regions[r][policy][INDEX][field] for r in REGIONS)
            if total != regions["Global"][policy][INDEX][field]:
                raise ValueError("regional counts disagree with global aggregate")
    return start, end, selected


def render(d):
    start, end, selected = evidence(d)
    span = f"{start:%H:%M}–{end:%H:%M} UTC"
    rows = (("Global", "primary", "Primary"), ("APAC", "primary", "Primary"),
            ("APAC", "fallback", "Fallback"), ("APAC", "checked", "Checked"))
    axes = ((256, 419, 92, 99, 536), (571, 715, 99, 99.5, 833))
    descriptions = []
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="436" '
           'viewBox="0 0 1000 436" role="img" aria-labelledby="title desc">',
           '<title id="title">Service Atlas regional reliability and reply validity</title>',
           '<rect width="1000" height="436" rx="18" fill="#10243e"/>',
           '<g font-family="Arial, Helvetica, sans-serif">']
    add = svg.append

    def text(x, y, value, size=18, fill=TEXT, bold=False, anchor="start"):
        add(f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" '
            f'font-weight="{700 if bold else 400}" text-anchor="{anchor}">{escape(value)}</text>')

    def scale(value, x0, x1, minimum):
        if not minimum <= value <= 100:
            raise ValueError("outside the display scale, widen the axis before rendering")
        return x0 + (value - minimum) / (100 - minimum) * (x1 - x0)

    text(30, 43, "One incident, four views", 31, bold=True)
    text(30, 74, "Synthetic AI requests   /   "+span, 18, SOFT)
    text(965, 43, "SERVICE ATLAS", 16, PASS, True, "end")
    text(965, 74, "Vertical ticks mark each target", 17, SOFT, anchor="end")
    add('<path d="M30 92H970 M30 143H970 M30 201H970 M30 259H970 M30 317H970 M30 375H970" '
        'stroke="#38516e"/>')
    text(30, 124, "Region", 17, SOFT, True)
    text(120, 124, "Policy", 17, SOFT, True)
    text(256, 124, "On time  ≥ 99%", 18, SOFT, True)
    text(571, 124, "Valid among timely  ≥ 99.5%", 18, SOFT, True)
    text(909, 124, "Both met?", 17, SOFT, True, "middle")
    for i, (region, key, label) in enumerate(rows):
        y = 172 + 58*i
        pair = selected[region, key]
        ok = all(met for _, met in pair)
        text(30, y+7, region, 19, TEXT, True)
        text(120, y+7, label, 19, SOFT)
        for (value, met), (x0, x1, floor, target, right) in zip(pair, axes):
            dot, marker = (scale(v, x0, x1, floor) for v in (value, target))
            color = PASS if met else FAIL
            add(f'<path d="M{x0} {y}H{x1}" stroke="#4a6583" stroke-width="5" stroke-linecap="round"/>')
            add(f'<path d="M{marker:.2f} {y-14}v28" stroke="#d5e2f4" stroke-width="2"/>')
            add(f'<circle cx="{dot:.2f}" cy="{y}" r="7" fill="{color}" stroke="#10243e" stroke-width="2"/>')
            text(right, y+7, f"{value:.3f}%", 20, color, True, "end")
        add(f'<rect x="868" y="{y-17}" width="82" height="34" rx="8" fill="{PASS if ok else FAIL}"/>')
        text(909, y+6, "YES" if ok else "NO", 17, "#13273d", True, "middle")
        descriptions.append(f"{region} {label} {pair[0][0]:.3f}% on time, {pair[1][0]:.3f}% valid.")
    text(30, 411, "Dot scales", 16, SOFT)
    for x0, x1, floor, _, _ in axes:
        text(x0, 411, f"{floor}%", 16, SOFT)
        text(x1, 411, "100%", 16, SOFT, anchor="end")
    svg.insert(2, '<desc id="desc">'+escape(span+". "+" ".join(descriptions))+'</desc>')
    return "\n".join(svg+["</g>", "</svg>", ""])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("replay", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    try:
        raw = render(json.loads(args.replay.read_bytes())).encode("utf-8")
        if args.check:
            if raw != (HERE / "regions.svg").read_bytes():
                sys.exit("Chart differs from replay")
            print("PASS | regional totals, thresholds and regions.svg verified")
        else:
            sys.stdout.buffer.write(raw)
    except (KeyError, IndexError, TypeError, OSError, ValueError, OverflowError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
