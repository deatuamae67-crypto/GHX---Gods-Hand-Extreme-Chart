"""Benchmark full indexed payload cost, not just entropy stream length."""
import argparse
import hashlib
import json
import random
from time import perf_counter
import ghx
import higher_order_entropy_research as h
import indexed_multisymbol_entropy_research as indexed
import compact_frequency_entropy_research as frequency
import compact_dictionary_entropy_research as dictionary

CASES=("order2","order3","random64","skewed")
def debruijn(order):
    a=[0]*(4*order);out=[]
    def visit(t,p):
        if t>order:
            if order%p==0:out.extend(a[1:p+1])
        else:
            a[t]=a[t-p];visit(t+1,p)
            for j in range(a[t-p]+1,4):
                a[t]=j;visit(t+1,t)
    visit(1,1)
    return out

def fixture(n,kind):
    rng=random.Random(921)
    if kind in ("order2","order3"):
        cycle=debruijn(int(kind[-1]))
        ids=[cycle[i%len(cycle)] for i in range(n)]
        k=4
    elif kind=="random64":
        k=64;ids=list(range(k))+[rng.randrange(k) for _ in range(n-k)]
    elif kind=="skewed":
        k=3;ids=[0,1,2]+[rng.randrange(1,3) if rng.randrange(100)==0 else 0 for _ in range(n-3)]
    else:raise ValueError("fixture")
    keys=[(0,b"[%d,1,0]"%i) for i in range(k)]
    raw=b"".join(ghx.RECORD.pack(0,len(keys[i][1]))+keys[i][1] for i in ids)
    return raw,ids,keys


def run(n,queries,cases):
    for kind in cases:
        raw,ids,keys=fixture(n,kind);digest=hashlib.sha256(raw).digest()
        old=[]
        for wire,info in indexed.candidates(raw):
            old.append((len(wire),45,info["checkpoint_stride"],wire))
            item=frequency.compact(wire,len(raw))
            if item is not None:
                parent=item[0]
                old.append((len(parent),46,info["checkpoint_stride"],parent))
                compact=dictionary.compact(parent,len(raw))
                if compact is not None:old.append((len(compact[0]),47,info["checkpoint_stride"],compact[0]))
        start=perf_counter();options=h.candidates(raw);encode=perf_counter()-start
        rng=random.Random(921);ordinals=[0,n-1]+[rng.randrange(n) for _ in range(queries-2)]
        for stride in h.STRIDES:
            prior=min((row for row in old if row[2]==stride),key=lambda row:row[:2])
            wire,info=min(((w,m) for w,m in options if m["stride"]==stride),key=lambda pair:len(pair[0]))
            best=min(prior[0],len(wire))
            start=perf_counter();view=h.View(wire,len(raw));parse=perf_counter()-start
            start=perf_counter();view.verify(digest);verify=perf_counter()-start
            start=perf_counter()
            for i in ordinals:
                if view.record_at(i)!=keys[ids[i]]:raise ValueError("lookup mismatch")
            lookup=perf_counter()-start
            print(json.dumps(dict(fixture=kind,notes=n,prior_tag=prior[1],prior_payload_bytes=prior[0],
                tag48_payload_bytes=len(wire),selected=48 if len(wire)<prior[0] else prior[1],
                best_payload_bytes=best,saved_bytes=prior[0]-best,bits_per_note=8*best/n,
                tag48_stream_bits_per_note=8*info["entropy_stream_bytes"]/n,
                record_sha256=digest.hex(),verified=True,queries=queries,
                parse_seconds=parse,verify_seconds=verify,mean_lookup_us=lookup*1e6/queries,
                candidate_search_seconds=encode,**info),sort_keys=True),flush=True)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--notes",type=int,default=20000)
    p.add_argument("--queries",type=int,default=200)
    p.add_argument("--cases",nargs="+",choices=CASES,default=CASES);a=p.parse_args()
    if not 256<=a.notes<=100000 or not 2<=a.queries<=10000:p.error("bounded research limits")
    run(a.notes,a.queries,a.cases)
if __name__=="__main__":main()
