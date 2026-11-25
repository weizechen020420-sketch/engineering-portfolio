"""Evaluate a support queue router and its manual-review policy."""

import argparse
from collections import Counter
import csv
from dataclasses import dataclass
import json
from pathlib import Path
import re

REVIEW = "review"
EXAMPLES = Path(__file__).with_name("data") / "tickets.csv"
TERMS = {
    "billing": {"charge": 1, "charged": 2, "invoice": 3, "payment": 2,
                "receipt": 2, "card declined": 3, "duplicate charge": 4,
                "tax": 1, "billing": 2},
    "account": {"password": 3, "login": 3, "log in": 3, "sign in": 3,
                "verification code": 3, "locked out": 3, "reset link": 3,
                "account": 1, "2fa": 2},
    "delivery": {"delivery": 2, "tracking": 3, "parcel": 1, "courier": 2,
                 "shipment": 2, "delivered": 2, "package": 1,
                 "shipping address": 3, "in transit": 3},
    "returns": {"return": 2, "send back": 3, "return label": 4,
                "exchange": 3, "refund": 2, "wrong size": 3,
                "rma": 4, "return window": 4},
    "technical": {"app": 1, "crash": 3, "crashes": 3, "error": 2,
                  "blank screen": 4, "api": 3, "upload": 2,
                  "sync": 2, "freezes": 3, "server": 2},
}


def normalize(text):
    return " ".join(re.findall(r"[a-z0-9]+", text.lower()))


@dataclass(frozen=True)
class Decision:
    queue: str
    evidence: tuple


def matches(text):
    normalized = f" {normalize(text)} "
    return {
        queue: tuple(term for term in terms if f" {term} " in normalized)
        for queue, terms in TERMS.items()
    }


def first_match(text):
    for queue, terms in matches(text).items():
        if terms:
            return Decision(queue, terms[:1])
    return Decision(REVIEW, ())


def rank_queues(text):
    ranked = []
    for queue, terms in matches(text).items():
        # A phrase such as "return label" already accounts for "return".
        distinct = tuple(
            term for term in terms
            if not any(term != other and f" {term} " in f" {other} " for other in terms)
        )
        ranked.append((sum(TERMS[queue][term] for term in distinct), queue, distinct))
    return sorted(ranked, key=lambda item: (-item[0], item[1]))


def selective(text, min_score, min_margin):
    first, second, *_ = rank_queues(text)
    score, queue, terms = first
    if score < min_score or score - second[0] < min_margin:
        return Decision(REVIEW, ())
    return Decision(queue, terms)


def load_tickets(path):
    with path.open(encoding="utf-8", newline="") as source:
        rows = list(csv.DictReader(source))
    if not rows:
        raise ValueError("ticket fixture is empty")
    identifiers = set()
    texts = set()
    for row in rows:
        text = normalize(row["text"])
        if not text or row["id"] in identifiers or text in texts:
            raise ValueError(f"blank or repeated ticket: {row['id']}")
        if row["split"] not in {"validation", "test"}:
            raise ValueError(f"unknown split: {row['split']}")
        if row["queue"] not in {*TERMS, REVIEW}:
            raise ValueError(f"unknown queue: {row['queue']}")
        identifiers.add(row["id"])
        texts.add(text)
    if {row["split"] for row in rows} != {"validation", "test"}:
        raise ValueError("both validation and test fixtures are needed")
    return rows


def proportion(a, b):
    return round(a / b, 3) if b else None


def measure(records):
    auto = [row for row in records if row["predicted"] != REVIEW]
    review_cases = [row for row in records if row["expected"] == REVIEW]
    wrong_auto = sum(row["predicted"] != row["expected"] for row in auto)
    manual = len(records) - len(auto)
    return {
        "tickets": len(records),
        "auto_routed": len(auto),
        "wrong_auto_routes": wrong_auto,
        "manual_reviews": manual,
        "coverage": proportion(len(auto), len(records)),
        "auto_route_precision": proportion(len(auto) - wrong_auto, len(auto)),
        "needed_review_caught": proportion(
            sum(row["predicted"] == REVIEW for row in review_cases), len(review_cases)
        ),
        "unsupported_evidence": sum(not row["evidence_grounded"] for row in auto),
        "total_cost": 5 * wrong_auto + manual,
    }


def predictions(rows, router):
    results = []
    for row in rows:
        choice = router(row["text"])
        text = f" {normalize(row['text'])} "
        grounded = bool(choice.evidence) and all(
            f" {term} " in text for term in choice.evidence
        )
        results.append({
            "id": row["id"], "expected": row["queue"], "predicted": choice.queue,
            "slice": row["slice"], "evidence": choice.evidence,
            "evidence_grounded": grounded,
        })
    return results


def calibrate(rows):
    candidates = []
    for score in range(1, 6):
        for margin in range(1, 5):
            stats = measure(predictions(rows, lambda text: selective(text, score, margin)))
            candidates.append((stats["total_cost"], stats["wrong_auto_routes"], score, margin))
    _, _, score, margin = min(candidates)
    return score, margin


def summarize(rows, router):
    records = predictions(rows, router)
    return {
        "overall": measure(records),
        "by_slice": {
            tag: measure([row for row in records if row["slice"] == tag])
            for tag in sorted({row["slice"] for row in records})
        },
        "confusion_counts": {
            f"{expected} -> {predicted}": count
            for (expected, predicted), count in sorted(
                Counter((row["expected"], row["predicted"]) for row in records).items()
            )
        },
        "errors": [row for row in records if row["expected"] != row["predicted"]],
    }


def evaluate(path):
    rows = load_tickets(path)
    validation = [row for row in rows if row["split"] == "validation"]
    test = [row for row in rows if row["split"] == "test"]
    score, margin = calibrate(validation)
    return {
        "validation_tickets": len(validation),
        "test_tickets": len(test),
        "thresholds": {"min_score": score, "min_margin": margin},
        "first_match": summarize(test, first_match),
        "selective": summarize(test, lambda text: selective(text, score, margin)),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=EXAMPLES)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--ticket", help="Show routing decisions for one ticket")
    args = parser.parse_args()
    if args.ticket is None:
        result = evaluate(args.data)
    else:
        rows = load_tickets(args.data)
        score, margin = calibrate([row for row in rows if row["split"] == "validation"])
        choices = {
            "first_match": first_match(args.ticket),
            "selective": selective(args.ticket, score, margin),
        }
        result = {
            name: {"queue": choice.queue, "evidence": choice.evidence}
            for name, choice in choices.items()
        }
    report = json.dumps(result, indent=2)
    if args.output:
        args.output.write_text(report + "\n", encoding="utf-8")
    else:
        print(report)


if __name__ == "__main__":
    main()
