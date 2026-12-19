"""Compare two saved order-ledger runs without opening a writable connection."""
import argparse
import hashlib
import json
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path
import re
from batch_audit import REPORT_VERSION, Window, run_report


def read_snapshot(db, key):
    row = db.execute('SELECT manifest,report FROM audit_runs WHERE run_id=?', (key,)).fetchone()
    if not row:
        raise ValueError('unknown run id')
    try:
        manifest = json.loads(row['manifest'])
        report = json.loads(row['report'])
        raw = json.dumps(manifest, sort_keys=True, separators=(',', ':')).encode()
        if hashlib.sha256(raw).hexdigest() != key:
            raise ValueError('run identity mismatch')
        if manifest['schema_version'] != REPORT_VERSION:
            raise ValueError('unsupported schema')
        for source in ('orders', 'settlements'):
            if not re.fullmatch('[0-9a-f]{64}', manifest['source_sha256'][source]):
                raise ValueError('invalid source digest')
        win = Window.parse(**manifest['window'])
        if vars(win) != manifest['window']:
            raise ValueError('unexpected window encoding')
        if report != run_report(db, key, manifest):
            raise ValueError('saved report differs from its staged rows')
    except (TypeError, AttributeError, KeyError, json.JSONDecodeError) as error:
        raise ValueError('incomplete run') from error
    return report


def differences(before, after, include_unchanged=False, order=None):
    """Keep incomparable, disappearing, and excluded evidence out of resolutions."""
    old, new = [r['manifest']['window'] for r in (before, after)]
    if any(old[k] != new[k] for k in ('start', 'end')):
        raise ValueError('different accounting windows')
    if old['as_of'] >= new['as_of']:
        raise ValueError('second cutoff must be later')
    def index(report):
        entries = {(e['order_id'], e['currency']): e for e in report['records']}
        if len(entries) != len(report['records']):
            raise ValueError('duplicate order and currency')
        return {k:v for k,v in entries.items() if order is None or k[0] == order}
    a, b = index(before), index(after)
    all_keys = sorted(a.keys() | b.keys())
    # An order with only quarantined source rows never reaches the totals.
    # Track it separately rather than inventing an order/currency pair.
    def issues(report):
        return [x for x in report["input_issues"]
                if order is None or x["order_id"] == order]

    input_issues = [issues(report) for report in (before, after)]
    excluded = {x["order_id"] for x in input_issues[1]
                if x["order_id"] and x["code"] != "duplicate_row"}
    if not all_keys and order is not None and order not in excluded:
        raise ValueError("order has no visible pairs or current input issues")
    records, changes, reviewed = [], Counter(), set(excluded)
    issue_only = sorted(excluded - {key[0] for key in b})
    for k in all_keys:
        x, y = a.get(k), b.get(k)
        if y is None:
            label = 'excluded' if k[0] in excluded else 'disappeared'
        elif y['status'] == 'review':
            label = 'persistent' if x and x['status'] == 'review' else 'new_issue'
        elif x is None:
            label = 'new_match'
        elif x['status'] == 'review':
            label = 'resolved'
        elif x != y:
            label = 'changed_match'
        else:
            label = 'unchanged'
        changes[label] += 1
        if label in ('new_issue', 'persistent', 'excluded', 'disappeared'):
            reviewed.add(k[0])
        if include_unchanged or label != 'unchanged':
            records.append(dict(order_id=k[0], currency=k[1], transition=label, before=x, after=y))
    resolved_orders = {item['order_id'] for item in records if item['transition']=='resolved'} - reviewed
    return {
        'before':before['run_id'], 'after':after['run_id'], 'window':[old,new],
        'changed_sources':[src for src in ('orders','settlements')
            if before['manifest']['source_sha256'][src] != after['manifest']['source_sha256'][src]],
        'issue_counts': [dict(sorted(Counter(x['code'] for x in rows).items()))
                         for rows in input_issues],
        'excluded_only_orders': issue_only,
        'scope':order, 'pair_counts':dict(sorted(changes.items())),
        'review_order_count':len(reviewed),'resolved_orders':sorted(resolved_orders),
        'records':records,
    }


def compare_saved(path, first, second, *, include_unchanged=False, order=None):
    """Read a consistent SQLite snapshot. Never create or upgrade the original."""
    file = Path(path).resolve(strict=True)
    with closing(sqlite3.connect(file.as_uri()+'?mode=ro', uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        a = read_snapshot(db, first)
        b = read_snapshot(db, second)
        return differences(a,b,include_unchanged,order)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('db', type=Path)
    cli.add_argument('before')
    cli.add_argument('after')
    cli.add_argument('--order')
    cli.add_argument('--all', action='store_true', help='also print unchanged matched records')
    args = cli.parse_args()
    try:
        data = compare_saved(args.db, args.before, args.after, include_unchanged=args.all, order=args.order)
    except (ValueError, OSError, sqlite3.Error) as e:
        cli.exit(2, f'compare_runs: {e}\n')
    print(json.dumps(data, ensure_ascii=False, indent=2))


if __name__=='__main__':
    main()
