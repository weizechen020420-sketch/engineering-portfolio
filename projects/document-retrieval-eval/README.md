# Bilingual procedure retrieval

The support manual has English and Chinese paragraphs. Some procedures change over time or move to a staff-only revision. This tool returns the original paragraph with a stable `document/revision/paragraph` citation, or sends the question for review.

```sh
python3 retrieval.py --output results.json
python3 retrieval.py --query "Could I get a new copy of the tax receipt?"
python3 retrieval.py --date 2026-04-08 --query "Can I filter dates before the bulk order export?"
python3 -m unittest discover -v
```

Runs on Python 3.9 or later. A single query returns JSON containing the supplied date and role, then `status: cited` with the source text, or `status: review` with null evidence. The example corpus has 16 authored paragraphs across 11 documents, including simulated audience changes.

## Ranking and citation

Resolve the effective revision for the date, then filter by audience. Doing these steps in that order keeps a withdrawn public revision from reappearing after access tightens. Both rankers use the same eligible paragraphs. The baseline scores English words and Chinese character bigrams by overlap. The second uses BM25 on those tokens and weighted bilingual aliases to connect terms such as “tax receipt” and “发票.” The current ranker checks that the best paragraph covers each recognized topic, or at least two literal query tokens for an unrecognized topic. The score and margin thresholds are fitted to 52 calibration queries.

## Held-out run

| On 30 authored questions | Lexical | BM25 + aliases |
| --- | ---: | ---: |
| Correct citations among 20 answerable | 6 | 19 |
| Expected paragraph in top three | 10 | 20 |
| Declined among 10 unsupported | 10 | 8 |
| Estimated cost points | 14 | 17 |

The multilingual ranker correctly cited all four English-to-Chinese cases and four of five Chinese-to-English cases. Its two unsupported citations were questions about using an invoice as proof of residence and letting another person collect a parcel. The retrieved paragraphs explained the right topics, but did not establish those permissions. Under the fixed weights of one point for declining an answerable query, five for a wrong paragraph, and eight for citing an unsupported query, the conservative baseline costs less. The result separates better ranking from the harder decision of whether a paragraph supports the requested action.
