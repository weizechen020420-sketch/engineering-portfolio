"""Evaluate dated, access-aware retrieval of English and Chinese procedures."""

import argparse
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import date
import json
import math
from pathlib import Path
import re

from procedures import ALIASES, DEVELOPMENT, HELD_OUT, PASSAGES, VALIDATION


DEFAULT_DATE = "2026-11-20"
CALIBRATION = VALIDATION + DEVELOPMENT
STOP = set("a about after all an and are can could do for from get had has have how i "
           "in is it me my of on or please the to up was what when where which will with you your".split())
ENGLISH = re.compile(r"[a-z0-9]+")
HAN = re.compile(r"[\u3400-\u9fff]+")


def english(text):
    return [word for word in ENGLISH.findall(text.casefold()) if word not in STOP]


def lexical(text):
    tokens = english(text)
    for segment in HAN.findall(text):
        if len(segment) == 1:
            tokens.append(segment)
        else:
            tokens.extend(segment[index:index + 2] for index in range(len(segment) - 1))
    return tokens


def topics(text):
    recognized = set()
    lowered = text.casefold()
    normalized = " " + " ".join(ENGLISH.findall(lowered)) + " "
    for concept, aliases in ALIASES.items():
        for alias in aliases:
            match = alias in lowered if HAN.search(alias) else (
                " " + " ".join(ENGLISH.findall(alias)) + " " in normalized
            )
            if match:
                recognized.add("topic:" + concept)
                break
    return recognized


def visible_passages(as_of, role, passages=PASSAGES):
    """Resolve the effective revision before evaluating its audience."""
    current = {}
    for passage in passages:
        if passage.since <= as_of:
            key = (passage.since, passage.revision)
            current[passage.document] = max(current.get(passage.document, key), key)
    return [
        passage for passage in passages
        if current.get(passage.document) == (passage.since, passage.revision)
        and (passage.access == "public" or role == "staff")
    ]


def ranking(corpus, query, method):
    if method == "lexical":
        terms = set(lexical(query))
        scored = []
        for passage in corpus:
            document = set(lexical(passage.text))
            shared = len(terms & document)
            score = shared / math.sqrt(len(terms) * len(document)) if shared else 0
            scored.append((score, passage))
    else:
        query_topics = topics(query)
        documents = [
            (passage, Counter(lexical(passage.text) + sorted(topics(passage.text))))
            for passage in corpus
        ]
        df = Counter(token for _, tokens in documents for token in tokens)
        query_tokens = sorted(set(lexical(query)) | query_topics)
        average = sum(sum(tokens.values()) for _, tokens in documents) / max(1, len(documents))
        scored = []
        for passage, doc in documents:
            length_adjustment = 1.2 * (0.25 + 0.75 * sum(doc.values()) / max(1, average))
            score = 0.0
            for token in query_tokens:
                frequency = doc[token]
                if frequency:
                    inverse_frequency = math.log1p((len(documents) - df[token] + 0.5) / (df[token] + 0.5))
                    weight = 2.4 if token.startswith("topic:") else 1.0
                    score += weight * inverse_frequency * 2.2 * frequency / (frequency + length_adjustment)
            scored.append((score, passage))
    return sorted(
        ((round(score, 8), passage) for score, passage in scored if score > 0),
        key=lambda item: (-item[0], item[1].citation),
    )


@dataclass(frozen=True)
class Gate:
    score: float
    margin: float

    def accepts(self, ranked):
        if not ranked:
            return False
        best = ranked[0][0]
        second = ranked[1][0] if len(ranked) > 1 else 0
        margin = round((best - second) / best, 8)
        return best >= self.score and margin >= self.margin


def decision(candidates, gate, query_topics, query_terms):
    if not gate.accepts(candidates):
        return None
    best = candidates[0][1]
    if query_topics:
        return best if query_topics <= topics(best.text) else None
    return best if len(query_terms & set(lexical(best.text))) >= 2 else None


def metrics(results):
    counts = dict(total=len(results), answerable=0, correct_citations=0, wrong_citations=0,
                  unsupported_citations=0, answerable_declined=0, unsupported_declined=0, top3_hits=0)
    for row in results:
        expected, actual = row["expected"], row["citation"]
        if expected:
            counts["answerable"] += 1
            counts["top3_hits"] += expected in row["top3"]
            if actual is None:
                counts["answerable_declined"] += 1
            elif actual == expected:
                counts["correct_citations"] += 1
            else:
                counts["wrong_citations"] += 1
        else:
            counts["unsupported_declined" if actual is None else "unsupported_citations"] += 1
    counts["cost"] = 5 * counts["wrong_citations"] + 8 * counts["unsupported_citations"] + counts["answerable_declined"]
    return counts


def case_rankings(questions, method):
    return [
        (case, ranking(visible_passages(case.date, case.role), case.text, method),
         topics(case.text) if method == "multilingual" else set(), set(lexical(case.text)))
        for case in questions
    ]


def rows_for(ranked_cases, gate):
    rows = []
    for case, ranked, query_topics, query_terms in ranked_cases:
        passage = decision(ranked, gate, query_topics, query_terms)
        rows.append({
            "id": case.id, "slice": case.slice, "expected": case.expected,
            "citation": passage.citation if passage else None,
            "top3": [result.citation for _, result in ranked[:3]],
        })
    return rows


def choose_gate(ranked_cases):
    scores = {0.0}
    margins = {0.0}
    for _, ranking_result, _, _ in ranked_cases:
        if ranking_result:
            top = ranking_result[0][0]
            second = ranking_result[1][0] if len(ranking_result) > 1 else 0
            scores.add(top)
            margins.add(round((top - second) / top, 8))
    valid = []
    for score in sorted(scores):
        for margin in sorted(margins):
            gate = Gate(score, margin)
            outcome = metrics(rows_for(ranked_cases, gate))
            valid.append((outcome, gate))
    outcome, gate = min(valid, key=lambda item: (
        item[0]["correct_citations"] * 2 < item[0]["answerable"], item[0]["cost"],
        -item[0]["correct_citations"], item[1].score, item[1].margin,
    ))
    return gate, outcome


def evaluate():
    report = {
        "source": "authored procedural documents and queries",
        "corpus": {"documents": len({passage.document for passage in PASSAGES}), "passages": len(PASSAGES)},
        "validation_cases": len(CALIBRATION),
        "held_out_cases": len(HELD_OUT),
        "methods": {},
    }
    for method in ("lexical", "multilingual"):
        gate, validation = choose_gate(case_rankings(CALIBRATION, method))
        results = rows_for(case_rankings(HELD_OUT, method), gate)
        report["methods"][method] = {
            "gate": asdict(gate), "validation": validation, "held_out": metrics(results),
            "by_slice": {
                tag: metrics([row for row in results if row["slice"] == tag])
                for tag in sorted({row["slice"] for row in results})
            },
            "decisions": results,
        }
    return report


def inspect(text, as_of, role):
    gate, _ = choose_gate(case_rankings(CALIBRATION, "multilingual"))
    matches = ranking(visible_passages(as_of, role), text, "multilingual")
    passage = decision(matches, gate, topics(text), set(lexical(text)))
    return {
        "date": as_of,
        "role": role,
        "status": "cited" if passage else "review",
        "evidence": {"citation": passage.citation, "text": passage.text} if passage else None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--query", help="find one eligible cited paragraph")
    parser.add_argument("--date", type=date.fromisoformat, default=DEFAULT_DATE)
    parser.add_argument("--role", choices=("public", "staff"), default="public")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = evaluate() if args.query is None else inspect(args.query, args.date.isoformat(), args.role)
    encoded = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.write_text(encoded, encoding="utf-8")
    else:
        print(encoded, end="")


if __name__ == "__main__":
    main()
