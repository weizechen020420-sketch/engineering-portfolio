# Routing release review

The word-plus-character classifier sent fewer tickets to the wrong team, but it also introduced two wrong decisions in the same shipping scenario. This release gate makes that decision visible to the person reviewing the change.

## Run the comparison

From this directory, with Python 3.9 or later:

```sh
python3 release_review.py ../support-routing-eval/decisions.csv --output example.json --html example.html
python3 -m unittest discover -v
```

Open `example.html` to expand the slices and see the case IDs. With `--enforce`, a hold exits with status 1 after writing the artifacts. The CSV has one row per case with its ID, slice, scenario group, expected queue and both decisions. The cohort fingerprint covers case IDs, grouping and expected labels.

| Measure on 68 shared cases | Word | Word and characters |
| --- | ---: | ---: |
| Wrong automatic decisions | 22 | 17 |
| Manual reviews | 25 | 31 |
| Estimated cost points | 135 | 116 |

The release policy assigns five points to each wrong automatic decision and one point to each manual review. For this decision it uses a single cost for all wrong routes. The model benchmark uses a separate penalty for out-of-scope requests when it selects thresholds. The release gate allows eight extra reviews and at most one new wrong route in any slice of five cases or more.

The candidate stays below the review budget. Two new wrong decisions in the 16-case cross-mention slice put the release on hold, even with two other errors removed from the same slice. The case IDs identify both variants of the late-delivery message. The 95% scenario-group bootstrap interval for mean cost change is −0.80 to +0.19 per case. The interval includes zero, and the configured limits determine the decision.

## Keep a local review history

```sh
python3 review_app.py --database reviews.sqlite3
```

Open `http://127.0.0.1:8027` and paste the paired CSV. The history links to the saved decision, metrics, and affected cases. The app binds to loopback and accepts up to 1,000 cases in a 256 KiB request. Reimporting the same comparison opens the original record. Changing a decision creates a new record for the same cohort.

```sh
curl -H 'Content-Type: text/csv' --data-binary @../support-routing-eval/decisions.csv http://127.0.0.1:8027/api/reviews
curl http://127.0.0.1:8027/api/reviews
```

The POST response includes the report and its detail endpoint in the `Location` header. The tests exercise the WSGI request handlers directly, including persistence after restart and HTML rendering.
