"""Compare complete indexed wide-alphabet payloads on identical inputs."""
import argparse
import hashlib
import json
import random
from time import perf_counter
import wide_context_entropy_research as h
import wide_entropy_research as w
import compact_wide_index_research as c
from test_wide_context_entropy import fixture

def run(n,queries):
    for k in (257,1024,4096):
        for kind in ("uniform","skewed","contextual","order2"):
            raw,ids,keys=fixture(n,k,kind);digest=hashlib.sha256(raw).digest()
            old=w.candidates(raw);new=h.candidates(raw);rng=random.Random(921)
            ordinals=[0,n-1]+[rng.randrange(n) for _ in range(queries)]
            for parent,m in old:
                stride=m["stride"];compact,_=c.compact(parent,len(raw))
                prior=(49,parent) if len(parent)<=len(compact) else (50,compact)
                wire,info=min(((a,b) for a,b in new if b["stride"]==stride),key=lambda p:len(p[0]))
                v=h.View(wire,len(raw));v.verify(digest)
                start=perf_counter()
                for i in ordinals:
                    if v.record_at(i)!=keys[ids[i]]:raise ValueError("lookup mismatch")
                elapsed=perf_counter()-start
                best=min(len(wire),len(prior[1]))
                print(json.dumps(dict(k=k,fixture=kind,tag49_bytes=len(parent),
                    tag50_bytes=len(compact),tag51_bytes=len(wire),
                    selected=51 if len(wire)<len(prior[1]) else prior[0],
                    best_bytes=best,best_bits_per_note=8*best/n,
                    saved_bytes=len(prior[1])-best,queries=len(ordinals),
                    mean_lookup_us=elapsed*1e6/len(ordinals),
                    record_sha256=digest.hex(),verified=True,**info)),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--notes",type=int,default=100000)
    p.add_argument("--queries",type=int,default=200)
    a=p.parse_args()
    if not 4096<=a.notes<=100000 or not 1<=a.queries<=10000:p.error("bounded benchmark")
    run(a.notes,a.queries)
