"""Reproduce small sparse contextual payload measurements."""
import argparse
import hashlib
import json
import random
from time import perf_counter
import small_sparse_entropy_research as s
from test_small_sparse_entropy import fixture

CASES=('binary-rare','alternating','order2','order3','random64','uniform256')

def run(n,queries):
    for kind in CASES:
        raw,ids,keys=fixture(n,kind);digest=hashlib.sha256(raw).digest()
        start=perf_counter();options=s.candidates(raw)
        for stride in s.STRIDES:
            wire,meta=min(((w,m) for w,m in options if m['stride']==stride),key=lambda p:len(p[0]))
            v=s.View(wire,len(raw));v.verify(digest);rng=random.Random(921)
            ordinals=[0,n-1]+[rng.randrange(n) for _ in range(queries)]
            for i in ordinals:
                if v.record_at(i)!=keys[ids[i]]:raise ValueError('ordinal mismatch')
            print(json.dumps(dict(fixture=kind,notes=n,bits_per_note=8*len(wire)/n,
                record_sha256=digest.hex(),verified=True,queries=len(ordinals),
                candidate_and_query_seconds=perf_counter()-start,**meta)),flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--notes',type=int,default=100000)
    p.add_argument('--queries',type=int,default=200)
    a=p.parse_args()
    if not 4096<=a.notes<=100000 or not 1<=a.queries<=10000:p.error('bounded benchmark')
    run(a.notes,a.queries)
