"""Reproducible comparison. The optional scope rules were built after error analysis."""
from time import perf_counter
import json
import hashlib
import sys
from unittest.mock import patch
from batch_query import Batch
import retrieval as old
from procedures import HELD_OUT

def execute(f):
    with patch.object(old,'choose_gate',wraps=old.choose_gate) as seen:
        t=perf_counter()
        out=f()
        elapsed=perf_counter()-t
        digest=hashlib.sha256(json.dumps(out,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        return out,dict(seconds=round(elapsed,4),calibrations=seen.call_count,answers_sha256=digest)

def run():
    first,stats_a=execute(lambda:[old.inspect(q.text,q.date,q.role) for q in HELD_OUT])
    def new():
        runner=Batch()
        return [runner.inspect(q.text,q.date,q.role) for q in HELD_OUT]
    second,stats_b=execute(new)
    if first!=second:
        raise RuntimeError('answers differ')
    svc=Batch()
    checked=[svc.inspect(q.text,q.date,q.role,check_scope=True) for q in HELD_OUT]
    def citation(obj):
        return (obj.get('evidence') or {}).get('citation')
    def stats(data):
        return {'correct':sum(q.expected is not None and q.expected==citation(o) for q,o in zip(HELD_OUT,data)),
                'unsupported':sum(not q.expected and bool(citation(o)) for q,o in zip(HELD_OUT,data)),
                'wrong':sum(q.expected is not None and citation(o) not in (q.expected,None) for q,o in zip(HELD_OUT,data)),
                'answerable_declined':sum(bool(q.expected) and not citation(o) for q,o in zip(HELD_OUT,data))}
    return {'cases':len(first),'old':stats_a,'batch':stats_b,'answer_objects_equal':first==second,
            'base_metrics':stats(first), 'scope_metrics':stats(checked),
            'notice':'Optional scope rules designed after the evaluation. These results are not a blind validation.',
            'examples':[dict(id=q.id, question=q.text, role=q.role, date=q.date,expected=q.expected,
                             base=citation(a),optional=citation(b),reason=b.get('reason'))
                        for q,a,b in zip(HELD_OUT,first,checked)]}
if __name__=='__main__':
    print(json.dumps(run(),ensure_ascii=False,indent=2))
