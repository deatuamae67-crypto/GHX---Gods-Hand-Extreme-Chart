"""Reproduce the standalone tag-49 local benchmark."""
import argparse
import hashlib
import json
import random
import time
import wide_entropy_research as w
from test_wide_entropy import fixture

def run(n,queries):
    for k in (257,1024,4096):
        for skewed in (False,True):
            raw,ids,keys=fixture(n,k,skewed);digest=hashlib.sha256(raw).digest()
            start=time.perf_counter()
            wire,m=w.candidates(raw,(4096,))[0]
            v=w.View(wire,len(raw));v.verify(digest);rng=random.Random(921)
            for i in [0,len(ids)-1]+[rng.randrange(len(ids)) for _ in range(queries)]:
                if v.record_at(i)!=keys[ids[i]]:raise ValueError("lookup mismatch")
            print(json.dumps(dict(k=k,skewed=skewed,raw_bytes=len(raw),
                bits_per_note=8*len(wire)/len(ids),seconds=round(time.perf_counter()-start,3),
                record_sha256=digest.hex(),verified=True,queries=queries+2,**m)),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--notes",type=int,default=100000)
    p.add_argument("--queries",type=int,default=200)
    a=p.parse_args()
    if not 4096<=a.notes<=100000 or not 1<=a.queries<=10000:p.error("bounded benchmark")
    run(a.notes,a.queries)
