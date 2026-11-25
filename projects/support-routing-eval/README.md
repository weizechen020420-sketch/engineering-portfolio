# Selective support routing

A support queue should handle messages it recognizes and leave the rest to a person. This benchmark compares a forced nearest-centroid classifier with two versions that can pass a message to manual review.

```bash
python3 benchmark.py --output benchmark-results.json --decisions-csv decisions.csv
python3 benchmark.py --ticket "The clock arrived but I still need the original billing document."
python3 -m unittest -v
```

Python 3.9 or later runs the project. The report includes the cost and coverage trade-off at five validation operating points, errors by slice, and the paired decision export for the two gated models. The earlier phrase-based fixture still runs with `python3 router.py`.

## Method

The word model uses unigram and bigram TF-IDF vectors. The hybrid adds a character-trigram centroid with a fixed 35% weight. Both use cosine similarity and learn their vocabulary and centroids on the training split. A grid on the validation split sets the minimum score and top-two margin. It minimizes a cost of 5 points for a wrong queue, 8 for routing an unsupported ticket, and 1 for manual review, with at least 55% validation coverage. These weights express a preference for reviewing a ticket over sending it to the wrong team.

The authored fixture has 92 training, 62 validation, and 68 test tickets. Scenario wording and slot values change across splits. The test split holds 37 scenario groups, with 21 tickets labeled for review. The paired bootstrap resamples entire groups so variants of one scenario stay together.

## Results on the offline fixture

| Test policy | Correct auto-routes | Wrong in-scope routes | Unsupported auto-routes | Manual reviews | Cost |
| --- | ---: | ---: | ---: | ---: | ---: |
| Forced word | 25 | 22 | 21 | 0 | 278 |
| Gated word | 21 | 16 | 6 | 25 | 153 |
| Gated hybrid | 20 | 12 | 5 | 31 | 131 |

Validation selected the hybrid. Its routed precision fell from 91.4% on validation to 54.1% on the held-out scenarios. In one group, “meant to come by Friday” went to the damage queue. A pending card authorization and a posted double charge also need distinct handling. The score gap points toward a separate collection of paraphrases before changing the threshold again.

## Run a public benchmark

The CLINC150 adapter takes the official `data_full.json` file. It keeps the official test split and removes earlier copies of any exact normalized utterances that recur across splits.

```bash
python3 benchmark.py --clinc-json /path/to/data_full.json --output clinc-results.json --decisions-csv clinc-decisions.csv
```

Source data and terms are available in the [CLINC evaluation repository](https://github.com/clinc/oos-eval) and its [CC BY 3.0 license](https://github.com/clinc/oos-eval/blob/master/LICENSE). See [Larson et al., EMNLP 2019](https://aclanthology.org/D19-1131/) for the benchmark design.
