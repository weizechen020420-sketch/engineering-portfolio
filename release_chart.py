"""Recompute ScopeBench's bilingual release decision and draw an offline SVG."""

import argparse
import json
from pathlib import Path
import sys
from xml.sax.saxutils import escape

SETS = {"known": ("Q", 30, "Known questions"),
        "unseen": ("H", 24, "Unseen questions"),
        "challenge": ("X", 2, "Challenge cases")}
LANGS = ("en", "zh")
LABELS = ("Passed both runs", "Now passes", "Now fails", "Failed both runs")
PAPER, INK, MUTED = "#102b39", "#f4fbfc", "#b5ced7"
MINT, CORAL = "#84e2c7", "#ffad91"


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON key {key!r}")
        result[key] = value
    return result


def score(row, docs):
    gold = row["gold"]
    if not isinstance(gold, list) or len(set(gold)) != len(gold) or any(k not in docs for k in gold):
        raise ValueError("Invalid reference documents")
    marks = []
    for arm in ("base", "candidate"):
        if set(row[arm]) != set(LANGS):
            raise ValueError("Each policy needs English and Chinese results")
        values = [row[arm][lang] for lang in LANGS]
        if any(x is not None and x not in docs for x in values):
            raise ValueError("Unknown citation")
        marks.append([v in gold if gold else v is None for v in values])
    old, new = marks
    candidate = row["candidate"].values()
    return dict(before=all(old), after=all(new), fixed=not all(old) and all(new),
                regressed=any(a and not b for a, b in zip(old, new)),
                wrong_citation=any(v is not None and v not in gold for v in candidate),
                miss=bool(gold) and None in candidate)


def recount(data):
    """Count passes per pair but check regressions per language, including failed pairs."""
    rows = data["rows"]
    by_id = {r["id"]: r for r in rows}
    expected = {f"{p}{i:02d}": g for g, (p, n, _) in SETS.items() for i in range(1, n + 1)}
    if len(rows) != len(by_id) or {k: r["group"] for k, r in by_id.items()} != expected:
        raise ValueError("Expected one row per Q01–Q30, H01–H24 and X01–X02 in its own set")
    stats, tiles = {}, {}
    for group in SETS:
        marks = [score(by_id[k], data["docs"]) for k, g in expected.items() if g == group]
        stats[group] = dict(pairs=len(marks), **{k: sum(r[k] for r in marks) for k in marks[0]})
        # The tiles track the whole pair. A language regression can leave a pair failing.
        codes = {(True, True): 0, (False, True): 1, (True, False): 2, (False, False): 3}
        tiles[group] = [codes[r["before"], r["after"]] for r in marks]
    if (stats != data["summary"] or
            any(type(n) is not int for s in data["summary"].values() for n in s.values())):
        raise ValueError("The saved summary disagrees with the bilingual results")
    hold = any(r["wrong_citation"] or r["regressed"] or r["after"] < r["before"]
               for r in stats.values())
    decision = "HOLD" if hold else "READY"
    if data["decision"] != decision:
        raise ValueError("The saved release decision disagrees with the results")
    return stats, tiles, decision


def chart(data):
    stats, tiles, decision = recount(data)
    count = sum(s["wrong_citation"] for s in stats.values())
    issues = f'{count} {"pair" if count == 1 else "pairs"} with incorrect citations'
    details = " ".join(f'{SETS[g][2]} from {s["before"]} to {s["after"]} of {s["pairs"]}.'
                       for g, s in stats.items())
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 366" '
           'width="1000" height="366" role="img" aria-labelledby="title desc">',
           f'<title id="title">ScopeBench bilingual search review · {decision}</title>',
           f'<desc id="desc">A pair requires two correct results. {details} {issues}.</desc>',
           f'<rect width="1000" height="366" rx="18" fill="{PAPER}"/>',
           '<g font-family="Arial, Helvetica, sans-serif">']

    def label(x, y, text, size=17, color=MUTED, anchor="start", weight=400):
        svg.append(f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" '
                   f'font-weight="{weight}" text-anchor="{anchor}">{escape(text)}</text>')

    def tile(x, y, status):
        fill = (MINT, MINT, CORAL, PAPER)[status]
        border = ' stroke="#7293a1" stroke-width="1.5"' if status == 3 else ""
        svg.append(f'<rect x="{x}" y="{y-10}" width="13" height="20" rx="3" fill="{fill}"{border}/>')
        if status in (1, 2):
            mark = "M3 0h7M6.5 -3.5v7" if status == 1 else "M3 0h7"
            svg.append(f'<path transform="translate({x} {y})" d="{mark}" '
                       f'stroke="{PAPER}" stroke-width="2" stroke-linecap="round"/>')

    label(34, 46, "Bilingual search review", 30, INK, weight=700)
    label(34, 76, "A pair passes only if the English and Chinese results are both correct.", 18)
    ink = CORAL if decision == "HOLD" else MINT
    svg.append(f'<rect x="856" y="19" width="108" height="35" rx="7" fill="{ink}"/>')
    label(910, 44, decision, 21, PAPER, "middle", 700)
    label(964, 76, issues, 17, ink, "end")
    svg.append('<path d="M34 97H966 M34 268H966" stroke="#365261"/>')
    for x, header, anchor in [(34, "QUESTION SET", "start"), (254, "BASELINE", "middle"),
                              (388, "CANDIDATE", "middle"), (480, "ONE TILE PER PAIR", "start")]:
        label(x, 124, header, 14, MUTED, anchor, 700)
    for i, (group, s) in enumerate(stats.items()):
        y = 154 + 43 * i
        tone = MINT if s["after"] > s["before"] else CORAL if s["after"] < s["before"] else INK
        label(34, y + 7, SETS[group][2], 19, INK, weight=700)
        label(254, y + 8, f'{s["before"]}/{s["pairs"]}', 24, INK, "middle")
        svg.append(f'<path d="M309 {y}h24m-7 -7l7 7 -7 7" fill="none" stroke="#86a9b6" '
                   'stroke-linecap="round" stroke-linejoin="round" stroke-width="2"/>')
        label(388, y + 8, f'{s["after"]}/{s["pairs"]}', 25, tone, "middle", 700)
        for j, status in enumerate(tiles[group]):
            tile(480 + j * 16, y, status)
    for x, status in zip((35, 282, 509, 721), range(4)):
        tile(x, 295, status)
        label(x + 24, 301, LABELS[status], 17, INK)
    note = "A new error in either language blocks release, even if the pair already failed."
    tag = "Rule"
    h = next(r for r in data["rows"] if r["id"] == "H23")
    if (not h["gold"] and h["candidate"]["en"] == "D21" and "currencies" in h["en"]
            and data["docs"]["D21"]["body"] == "Invoices are grouped by month. Download a copy in Billing."):
        note = "The English question asks about currencies. The cited invoice guide lists no currency options."
        tag = "H23"
    svg.append('<rect x="21" y="318" width="958" height="36" rx="7" fill="#1d4050"/>')
    label(35, 342, tag, 17, ink, weight=700)
    label(92, 342, note, 17, "#d7e9ee")
    return "\n".join([*svg, "</g></svg>", ""])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("review", type=Path, help="ScopeBench review.json")
    parser.add_argument("--check", action="store_true", help="verify release.svg without writing it")
    args = parser.parse_args(argv)
    try:
        data = json.loads(args.review.read_bytes(), object_pairs_hook=unique)
        result = chart(data).encode("utf-8")
        if args.check:
            if result != Path(__file__).with_name("release.svg").read_bytes():
                print("release.svg differs from the review", file=sys.stderr)
                return 1
            print(f'PASS | {len(data["rows"])} pairs | {data["decision"]} | release.svg reproduced')
        else:
            sys.stdout.buffer.write(result)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"Cannot verify release chart: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
