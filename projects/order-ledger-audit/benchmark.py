"""Score ledger review decisions on a fixed set of injected settlement faults."""

import argparse
import csv
import json
import random
import tempfile
from contextlib import closing
from pathlib import Path

from batch_audit import BATCH_COLUMNS, Window, connect, reconcile


SCENARIO_REASON = {
    "equal_net": "refund_total_differs",
    "missing": "missing_settlement",
    "wrong_currency": "currency_mismatch",
    "conflicting_id": "source_row_excluded",
    "wrong_refund_sign": "source_row_excluded",
    "late_arrival": "missing_settlement",
}
BOOKED_AT = "2026-10-15T09:00:00Z"
AVAILABLE_AT = "2026-10-15T10:00:00Z"
LATE_AT = "2026-11-01T10:00:00Z"


def generate(orders, settlements, count, seed):
    per_scenario = count // 20
    distribution = [name for name in (*SCENARIO_REASON, "duplicate") for _ in range(per_scenario)]
    distribution.extend(["clean"] * (count - len(distribution)))
    generator = random.Random(seed)
    generator.shuffle(distribution)
    truth = {}
    with orders.open("w", encoding="utf-8", newline="") as first, settlements.open("w", encoding="utf-8", newline="") as second:
        order_writer, settle_writer = [csv.writer(stream, lineterminator="\n") for stream in (first, second)]
        order_writer.writerow(BATCH_COLUMNS)
        settle_writer.writerow(BATCH_COLUMNS)
        for index, scenario in enumerate(distribution):
            order = f"ORD-{index:06d}"
            truth[order] = scenario
            currency = generator.choice(("USD", "GBP", "HKD"))
            captured = generator.randint(5000, 20000)
            refunded = generator.randint(500, 2500)
            order_writer.writerow((f"o-{index}-c", order, currency, "capture", captured, BOOKED_AT, AVAILABLE_AT))
            order_writer.writerow((f"o-{index}-r", order, currency, "refund", -refunded, BOOKED_AT, AVAILABLE_AT))
            if scenario == "missing":
                continue
            amount_delta = 300 if scenario == "equal_net" else 0
            if scenario == "wrong_currency":
                currency = "JPY"
            availability = LATE_AT if scenario == "late_arrival" else AVAILABLE_AT
            capture_row = (f"s-{index}-c", order, currency, "capture", captured - amount_delta, BOOKED_AT, availability)
            refund_amount = refunded if scenario == "wrong_refund_sign" else amount_delta - refunded
            settle_writer.writerow(capture_row)
            settle_writer.writerow((f"s-{index}-r", order, currency, "refund", refund_amount, BOOKED_AT, availability))
            if scenario == "conflicting_id":
                settle_writer.writerow((*capture_row[:4], captured + 1, *capture_row[5:]))
            if scenario == "duplicate":
                settle_writer.writerow(capture_row)
    return truth


def score(report, truth, *, early):
    net_review, audit_review = set(), set()
    explained = {name: 0 for name in SCENARIO_REASON}
    counted_explanations = set()
    for row in report["records"]:
        order = row["order_id"]
        if row["capture_delta_minor"] != row["refund_delta_minor"]:
            net_review.add(order)
        if row["status"] == "review":
            audit_review.add(order)
        scenario = truth[order]
        if order not in counted_explanations and SCENARIO_REASON.get(scenario) in row["reasons"]:
            explained[scenario] += 1
            counted_explanations.add(order)
    expected = {
        order for order, scenario in truth.items()
        if scenario in SCENARIO_REASON and (early or scenario != "late_arrival")
    }
    counts = {}
    for method, reviews in (("net_only", net_review), ("gross_and_lineage", audit_review)):
        counts[method] = {
            "true_positive": len(reviews & expected),
            "false_positive": len(reviews - expected),
            "false_negative": len(expected - reviews),
            "true_negative": len(truth) - len(reviews | expected),
        }
    return {
        "input_rows": sum(item["rows"] for item in report["input_selection"]),
        "decisions": counts,
        "expected_reason_found": explained,
        "input_issues": report["summary"]["input_issues"],
    }


def run_benchmark(count, seed):
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        orders, settlements = root / "orders.csv", root / "settlements.csv"
        truth = generate(orders, settlements, count, seed)
        start, end = "2026-10-01T00:00:00Z", "2026-11-01T00:00:00Z"
        early_window = Window.parse(start, end, "2026-11-01T00:00:00Z")
        later_window = Window.parse(start, end, "2026-11-02T00:00:00Z")
        with closing(connect(root / "audit.sqlite")) as db:
            early = reconcile(db, orders, settlements, early_window)
            later = reconcile(db, orders, settlements, later_window)
            replay = reconcile(db, orders, settlements, early_window)
            assert db.execute("SELECT COUNT(*) FROM audit_runs").fetchone()[0] == 2
        return {
            "dataset": "seeded synthetic orders and settlements",
            "seed": seed,
            "orders": count,
            "cases_per_scenario": count // 20,
            "early": score(early, truth, early=True),
            "later": score(later, truth, early=False),
            "early_snapshot_replayed": replay == early,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--orders", type=int, default=10000)
    parser.add_argument("--seed", type=int, default=2027)
    args = parser.parse_args()
    if args.orders < 20:
        parser.error("--orders must be at least 20")
    print(json.dumps(run_benchmark(args.orders, args.seed), indent=2))


if __name__ == "__main__":
    main()
