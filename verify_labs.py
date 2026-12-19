"""Verify three trusted sibling projects with Python 3.9+ and Node.js 20+."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent


def require(test, reason):
    if not test:
        raise ValueError(reason)


def project(root, name):
    options = [root / s for s in (name, name + '-main') if (root / s).is_dir()]
    require(len(options) == 1, 'Expected a single checkout of ' + name)
    return options[0]


def call(folder, *args, expected=0):
    p = subprocess.run(args, cwd=folder, timeout=90, capture_output=True)
    require(p.returncode == expected,
            f'{folder.name} {args[1:]} exited {p.returncode}, expected {expected}. '
            + (p.stdout + p.stderr)[-700:].decode('utf8', errors='replace'))
    return p


def python_tests(folder, minimum):
    log = call(folder, sys.executable, '-B', '-m', 'unittest', 'discover').stderr
    match = re.search(rb'^Ran (\d+) tests in ', log, re.M)
    require(match and int(match[1]) >= minimum and log.strip().endswith(b'\nOK'),
            'Incomplete discovery in ' + folder.name)
    return int(match[1])


def validate(root):
    sync, atlas, locale = [project(root, n) for n in
                           ('syncclinic', 'service-atlas', 'localeproof')]
    py = (sys.executable, '-B')
    node = shutil.which('node')
    require(node, 'Install Node.js 20+ or add node to PATH')
    require(int(call(HERE, node, '-p', 'process.versions.node.split(".")[0]').stdout) >= 20,
            'Use Node.js 20+ for the combined TAP report')

    count = python_tests(sync, 36)
    call(sync, *py, 'syncclinic.py', '--check')
    repair = call(sync, *py, 'syncclinic.py', '--case', 'cycle', '--repair').stdout
    require(repair == (sync / 'repair.json').read_bytes(), 'Different recovery snapshot')
    before, after = (json.loads(repair)[key] for key in ('before', 'after'))
    require((before['stored'], before['checkpoint'], after['requests'], after['stored'],
             after['verified']) == (3, 'p2', 2, 9, True), 'Incorrect recovery')
    plan = json.loads(call(sync, *py, 'plan.py', '--rows', '12000').stdout)
    require(plan['ordered_results_verified'] == 12, 'Expected all queue queries to match')

    tests = python_tests(atlas, 16)
    call(atlas, *py, 'atlas.py', '--check')
    call(atlas, node, 'dashboard_test.js')
    call(HERE, *py, 'atlas_chart.py', str(atlas / 'replay.json'), '--check')
    data = json.loads((atlas / 'replay.json').read_bytes())
    require(set(data['regions']) == {'Global', 'APAC', 'EMEA', 'AMER'}, 'Coverage changed')
    windows = sum(len(slots) for group in data['regions'].values() for slots in group.values())
    require(windows == 120, 'Incomplete dashboard coverage')

    tap = call(locale, node, '--test', '--test-reporter=tap', 'test.cjs', 'test_preview.cjs').stdout
    results = {key.decode(): int(val) for key, val in
               re.findall(rb'^# (pass|tests|skipped|todo|cancelled|fail) (\d+)\s*$', tap, re.M)}
    require(results.get('tests', 0) >= 22 and results.get('pass') == results['tests'],
            'Incomplete Node test coverage')
    draft = json.loads(call(locale, node, 'check.cjs', '--demo', expected=1).stdout)
    fixed = json.loads(call(locale, node, 'check.cjs', '--fixed').stdout)
    require((draft['passed'], fixed['passed'], fixed['total'], len(draft['issues']),
             fixed['issues']) == (4, 10, 10, 6, []), 'Translation example changed')
    require(len(Counter(i['path'] for i in draft['issues'])) == 6, 'Expected six distinct paths')
    return {'syncclinic': {'tests': count, 'resumed_requests': after['requests'],
                            'checked_queries': plan['ordered_results_verified']},
            'service-atlas': {'tests': tests, 'dashboard_states': windows},
            'localeproof': {'tests': results['pass'], 'issues': len(draft['issues'])},
            'tests': count + tests + results['pass']}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=HERE.parent)
    args = parser.parse_args()
    try:
        print(json.dumps(validate(args.root.resolve()), indent=2))
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as exc:
        sys.exit(f'Could not verify labs: {exc}')
