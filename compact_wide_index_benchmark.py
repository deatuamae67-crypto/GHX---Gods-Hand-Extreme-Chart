"""Reproduce tag-49/tag-50 payload comparisons at identical strides."""
import argparse
import hashlib
import json
import random
import wide_entropy_research as w
import compact_wide_index_research as c
from test_wide_entropy import fixture

def run(n,queries):
    for k in (257,1024,4096):
        for skew in (False,True):
            raw,ids,keys=fixture(n,k,skew)
            digest=hashlib.sha256(raw).digest();rng=random.Random(921)
            for old,m in w.candidates(raw):
                wire,meta=c.compact(old,len(raw))
                v=c.View(wire,len(raw));v.verify(digest)
                if c.decode(wire,len(raw))!=raw:raise ValueError("inverse mismatch")
                for i in [0,len(ids)-1]+[rng.randrange(len(ids)) for _ in range(queries)]:
                    if v.record_at(i)!=keys[ids[i]]:raise ValueError("lookup mismatch")
                print(json.dumps(dict(k=k,skewed=skew,notes=n,old_bytes=len(old),
                    compact_bytes=len(wire),selected=50 if len(wire)<len(old) else 49,
                    best_bits_per_note=8*min(len(wire),len(old))/n,queries=queries+2,
                    record_sha256=digest.hex(),verified=True,**meta)),flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--notes",type=int,default=100000)
    p.add_argument("--queries",type=int,default=200)
    a=p.parse_args()
    if not 4096<=a.notes<=100000 or not 1<=a.queries<=10000:p.error("bounded benchmark")
    run(a.notes,a.queries)
