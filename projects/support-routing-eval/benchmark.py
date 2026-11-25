"""Train and evaluate a selective intent classifier with sparse TF-IDF."""

import argparse
from collections import Counter, defaultdict
import csv
from dataclasses import asdict, dataclass
import json
import math
from pathlib import Path
import random

from benchmark_data import OOS, SPLITS, clinc_benchmark, normalized, offline_fixture, words


REVIEW = "manual_review"
MIX = 0.35


def word_features(text):
    tokens = words(text)
    return tokens + [left + " " + right for left, right in zip(tokens, tokens[1:])]


def char_features(text):
    features = []
    for token in words(text):
        bounded = "^" + token + "$"
        features.extend(bounded[i:i + 3] for i in range(len(bounded) - 2))
    return features


def unit_vector(vector):
    length = math.sqrt(math.fsum(value * value for value in vector.values()))
    return {key: value / length for key, value in vector.items()} if length else {}


class Centroids:
    """Sparse cosine index. Query tokens vote only for matching intent centroids."""

    def __init__(self, training, features):
        self.features = features
        documents = [(row.label, Counter(features(row.text))) for row in training]
        frequency = Counter(key for _, tokens in documents for key in tokens)
        self.idf = {
            token: 1 + math.log((1 + len(documents)) / (1 + count))
            for token, count in frequency.items()
        }
        sums = defaultdict(Counter)
        for label, tokens in documents:
            sums[label].update(self.vector(tokens))
        self.labels = tuple(sorted(sums))
        self.postings = defaultdict(list)
        for label in self.labels:
            for token, weight in unit_vector(sums[label]).items():
                self.postings[token].append((label, weight))

    def vector(self, tokens):
        return unit_vector({
            token: (1 + math.log(count)) * self.idf[token]
            for token, count in sorted(tokens.items()) if token in self.idf
        })

    def scores(self, text):
        scores = dict.fromkeys(self.labels, 0.0)
        for token, value in self.vector(Counter(self.features(text))).items():
            for label, weight in self.postings.get(token, ()):
                scores[label] += value * weight
        return scores


@dataclass(frozen=True)
class Score:
    label: str
    similarity: float
    margin: float


def rank(scores):
    top, second = sorted(scores, key=lambda key: (-scores[key], key))[:2]
    return Score(top, round(scores[top], 8), round(scores[top] - scores[second], 8))


def score_ticket(text, word_model, char_model):
    word = word_model.scores(text)
    char = char_model.scores(text)
    hybrid = {label: (1 - MIX) * value + MIX * char[label] for label, value in word.items()}
    return rank(word), rank(hybrid)


@dataclass(frozen=True)
class Gate:
    min_similarity: float
    min_margin: float

    def decide(self, score):
        if score.similarity <= 0 or score.similarity < self.min_similarity or score.margin < self.min_margin:
            return REVIEW
        return score.label


@dataclass(frozen=True)
class Costs:
    wrong_queue: int = 5
    out_of_scope_route: int = 8
    manual_review: int = 1

    def outcome(self, truth, action):
        if action == REVIEW:
            return self.manual_review
        if truth == OOS:
            return self.out_of_scope_route
        if truth != action:
            return self.wrong_queue
        return 0


def proportions(count, denominator):
    return round(count / denominator, 6) if denominator else None


def operating_metrics(rows, actions, costs):
    result = Counter()
    result["tickets"] = len(rows)
    for row, action in zip(rows, actions):
        result["cost_points"] += costs.outcome(row.label, action)
        if row.label == OOS:
            result["out_of_scope"] += 1
            result["out_of_scope_reviewed" if action == REVIEW else "out_of_scope_routed"] += 1
        else:
            result["in_scope"] += 1
            if action == REVIEW:
                result["in_scope_reviewed"] += 1
            elif action == row.label:
                result["correct_automatic_routes"] += 1
            else:
                result["wrong_in_scope_routes"] += 1
    reviewed = result["in_scope_reviewed"] + result["out_of_scope_reviewed"]
    routed = len(rows) - reviewed
    return {
        "tickets": len(rows),
        "in_scope": result["in_scope"],
        "out_of_scope": result["out_of_scope"],
        "routed": routed,
        "reviewed": reviewed,
        "correct_automatic_routes": result["correct_automatic_routes"],
        "wrong_in_scope_routes": result["wrong_in_scope_routes"],
        "out_of_scope_routed": result["out_of_scope_routed"],
        "coverage": proportions(routed, len(rows)),
        "routed_precision": proportions(result["correct_automatic_routes"], routed),
        "out_of_scope_recall": proportions(result["out_of_scope_reviewed"], result["out_of_scope"]),
        "cost_points": result["cost_points"],
    }


def grid(values):
    """Use validation quantiles to bound the grid across dataset sizes."""
    ordered = sorted(values)
    return sorted({0.0, *(ordered[(len(ordered) - 1) * i // 10] for i in range(1, 10))})


def choices(rows, scores, costs):
    candidates = []
    for similarity in grid([score.similarity for score in scores]):
        for margin in grid([score.margin for score in scores]):
            gate = Gate(similarity, margin)
            actions = [gate.decide(score) for score in scores]
            stats = operating_metrics(rows, actions, costs)
            candidates.append((gate, stats))
    return candidates


def choose_gate(candidates, min_coverage):
    eligible = [(gate, stats) for gate, stats in candidates
                if stats["routed"] / stats["tickets"] >= min_coverage]
    if not eligible:
        max_routes = max(stats["routed"] for _, stats in candidates)
        eligible = [(gate, stats) for gate, stats in candidates if stats["routed"] == max_routes]
    return min(eligible, key=lambda item: (
        item[1]["cost_points"], item[1]["out_of_scope_routed"], -item[1]["routed"],
        item[0].min_similarity, item[0].min_margin,
    ))


def validate_splits(rows):
    by_split = {split: [] for split in SPLITS}
    text_splits = {}
    for row in rows:
        text = normalized(row.text)
        if not text or (text in text_splits and text_splits[text] != row.split):
            raise ValueError(f"empty or cross-split duplicate text in {row.id}")
        text_splits[text] = row.split
        by_split[row.split].append(row)
    if any(not split for split in by_split.values()):
        raise ValueError("training, validation, and test samples are required")
    labels = {row.label for row in by_split["train"] if row.label != OOS}
    if len(labels) < 2 or any(row.label not in labels | {OOS} for row in rows):
        raise ValueError("evaluation intents must match at least two training intents")
    if any(not any(row.label == OOS for row in by_split[split]) for split in ("validation", "test")):
        raise ValueError("validation and test each need unsupported examples")
    return by_split


def summary(rows, actions, scores, costs):
    by_slice = defaultdict(list)
    confusion = Counter()
    issue_examples = defaultdict(list)
    for row, action, score in zip(rows, actions, scores):
        by_slice[row.slice].append((row, action))
        confusion[(row.label, action)] += 1
        if row.label == OOS and action != REVIEW:
            issue = "unsupported_routed"
        elif row.label != OOS and action == REVIEW:
            issue = "reviewed_in_scope"
        elif row.label != OOS and row.label != action:
            issue = "wrong_intent"
        else:
            continue
        if len(issue_examples[issue]) < 4:
            issue_examples[issue].append({
                "ticket_id": row.id, "expected": row.label, "action": action,
                "top_intent": score.label, "similarity": score.similarity, "margin": score.margin,
            })
    slices = {}
    for tag, samples in sorted(by_slice.items()):
        slice_rows, slice_actions = zip(*samples)
        slices[tag] = operating_metrics(slice_rows, slice_actions, costs)
    return {
        "overall": operating_metrics(rows, actions, costs),
        "by_slice": slices,
        "confusion_pairs": [
            {"expected": expected, "action": action, "count": number}
            for (expected, action), number in sorted(confusion.items())
        ],
        "failure_examples": dict(sorted(issue_examples.items())),
    }


def paired_group_interval(rows, reference, candidate, costs, repetitions=400):
    """Resample whole scenarios so slot variants stay together."""
    groups = defaultdict(lambda: [0, 0])
    for row, old, new in zip(rows, reference, candidate):
        groups[row.group][0] += costs.outcome(row.label, old) - costs.outcome(row.label, new)
        groups[row.group][1] += 1
    blocks = list(groups.values())
    rng = random.Random(9027)
    samples = []
    for _ in range(repetitions):
        block_sample = rng.choices(blocks, k=len(blocks))
        samples.append(sum(item[0] for item in block_sample) / sum(item[1] for item in block_sample))
    samples.sort()
    return {
        "measure": "fewer cost points per ticket",
        "scenario_groups": len(blocks),
        "repetitions": repetitions,
        "lower_95": round(samples[repetitions * 25 // 1000], 6),
        "upper_95": round(samples[repetitions * 975 // 1000 - 1], 6),
    }


def train_models(by_split):
    training = [row for row in by_split["train"] if row.label != OOS]
    return Centroids(training, word_features), Centroids(training, char_features)


def fit_gates(validation, validation_scores, costs, min_coverage):
    gates = {}
    for name, scores in zip(("word_gated", "hybrid_gated"), validation_scores):
        candidates = choices(validation, scores, costs)
        gate, stats = choose_gate(candidates, min_coverage)
        gates[name] = {
            "gate": gate,
            "validation": stats,
            "candidates": candidates,
            "validation_coverage_target_met": stats["routed"] / len(validation) >= min_coverage,
        }
    selected = min(gates, key=lambda name: (
        not gates[name]["validation_coverage_target_met"],
        gates[name]["validation"]["cost_points"], name,
    ))
    return gates, selected


def evaluate_run(rows, source, min_coverage=0.55):
    by_split = validate_splits(rows)
    models = train_models(by_split)
    costs = Costs()
    validation = by_split["validation"]
    test = by_split["test"]
    validation_scores = list(zip(*(score_ticket(row.text, *models) for row in validation)))
    test_scores = list(zip(*(score_ticket(row.text, *models) for row in test)))
    gates, selected = fit_gates(validation, validation_scores, costs, min_coverage)
    policies = {}
    test_actions = {}
    forced_word = [score.label for score in test_scores[0]]
    for index, (name, fitted) in enumerate(gates.items()):
        gate = fitted["gate"]
        actions = [gate.decide(score) for score in test_scores[index]]
        test_actions[name] = actions
        result = summary(test, actions, test_scores[index], costs)
        result["gate"] = asdict(gate)
        result["validation"] = fitted["validation"]
        result["validation_coverage_target_met"] = fitted["validation_coverage_target_met"]
        result["operating_points"] = []
        for target in (0.40, 0.55, 0.70, 0.85, 1.0):
            point, fit = choose_gate(fitted["candidates"], target)
            point_actions = [point.decide(score) for score in test_scores[index]]
            result["operating_points"].append({
                "validation_coverage_target": target,
                "validation": fit,
                "gate": asdict(point),
                "test": operating_metrics(test, point_actions, costs),
            })
        result["paired_cost_interval_vs_word_closed"] = paired_group_interval(
            test, forced_word, actions, costs,
        )
        policies[name] = result
    report = {
        "data": source,
        "split_sizes": {
            name: {
                "tickets": len(split), "scenario_groups": len({row.group for row in split}),
                "out_of_scope": sum(row.label == OOS for row in split),
            }
            for name, split in by_split.items()
        },
        "in_scope_intents": len(models[0].labels),
        "character_weight": MIX,
        "costs": asdict(costs),
        "validation_coverage_target": min_coverage,
        "policy_selected_by_validation": selected,
        "word_closed": summary(test, forced_word, test_scores[0], costs),
        **policies,
    }
    paired_rows = [
        {
            "case_id": row.id,
            "slice": row.slice,
            "group": row.group,
            "expected": REVIEW if row.label == OOS else row.label,
            "baseline": old,
            "candidate": new,
        }
        for row, old, new in zip(test, test_actions["word_gated"], test_actions["hybrid_gated"])
    ]
    return report, paired_rows


def evaluate(rows, source, min_coverage=0.55):
    return evaluate_run(rows, source, min_coverage)[0]


def classify(rows, text, min_coverage=0.55):
    by_split = validate_splits(rows)
    models = train_models(by_split)
    validation = by_split["validation"]
    validation_scores = list(zip(*(score_ticket(row.text, *models) for row in validation)))
    gates, selected = fit_gates(validation, validation_scores, Costs(), min_coverage)
    results = {}
    for (name, fitted), score in zip(gates.items(), score_ticket(text, *models)):
        gate = fitted["gate"]
        results[name] = {
            "top_intent": score.label,
            "similarity": score.similarity,
            "margin": score.margin,
            "gate": asdict(gate),
            "action": gate.decide(score),
        }
    return {"policy_selected_by_validation": selected, "decisions": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clinc-json", type=Path, help="use CLINC150 data_full.json")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--decisions-csv", type=Path,
                        help="export paired held-out decisions for the gated word and hybrid models")
    parser.add_argument("--ticket", help="inspect the selected policy and scores for one message")
    parser.add_argument("--min-coverage", type=float, default=0.55,
                        help="required fraction of validation tickets routed automatically")
    args = parser.parse_args()
    if not 0 <= args.min_coverage <= 1:
        parser.error("--min-coverage must be between 0 and 1")
    if args.ticket is not None and args.decisions_csv:
        parser.error("--decisions-csv needs a benchmark run")
    rows, source = clinc_benchmark(args.clinc_json) if args.clinc_json else offline_fixture()
    if args.ticket is None:
        report, paired_rows = evaluate_run(rows, source, args.min_coverage)
        if args.decisions_csv:
            with args.decisions_csv.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=list(paired_rows[0]), lineterminator="\n")
                writer.writeheader()
                writer.writerows(paired_rows)
    else:
        report = classify(rows, args.ticket, args.min_coverage)
    result = json.dumps(report, indent=2) + "\n"
    if args.output:
        args.output.write_text(result, encoding="utf-8")
    else:
        print(result, end="")


if __name__ == "__main__":
    main()
