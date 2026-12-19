"""Self-contained reproduction for the window fixtures or seeded workload."""
import argparse
import hashlib
import json
import tempfile
from time import perf_counter
from pathlib import Path
from contextlib import closing
from batch_audit import Window, connect, reconcile
from benchmark import generate
from compare_runs import compare_saved

HERE = Path(__file__).resolve().parent
def play(count=None):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/'runs.sqlite'
        orders, settlements = (HERE/'fixtures'/f'{x}.window.csv' for x in ('orders','settlements'))
        if count is not None:
            orders,settlements = Path(tmp)/'orders.csv',Path(tmp)/'settlements.csv'
            truth = generate(orders,settlements,count,2027)
        with closing(connect(path)) as db:
            a,b = (reconcile(db,orders,settlements,Window.parse(
                '2026-10-01T00:00:00Z','2026-11-01T00:00:00Z',t))
                for t in ('2026-11-01T00:00:00Z','2026-11-01T12:00:00Z'))
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        start = perf_counter()
        delta = compare_saved(path,a['run_id'],b['run_id'])
        sec = perf_counter()-start
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise RuntimeError('database changed')
        if count is None:
            return delta
        expected = {k for k,v in truth.items() if v=='late_arrival'}
        actual = set(delta['resolved_orders'])
        if actual != expected:
            raise RuntimeError('unexpected resolution set')
        return dict(dataset='synthetic',seed=2027,orders=count,
            rows_in_each_run=sum(r['rows'] for r in a['input_selection']),
            expected=len(expected),resolved_late_orders=len(actual & expected),
            unexpected_resolutions=len(actual-expected),missed=len(expected-actual),
            review_orders=delta['review_order_count'],pair_counts=delta['pair_counts'],
            seconds_including_revalidation=round(sec,4),database_unchanged=True)
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--orders',type=int)
    count=parser.parse_args().orders
    if count is not None and count<20:
        parser.error('use at least 20 orders')
    print(json.dumps(play(count),indent=2))
