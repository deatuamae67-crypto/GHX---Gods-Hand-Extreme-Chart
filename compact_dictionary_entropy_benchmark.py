"""Measure indexed dictionary compression including all framing overhead."""
import argparse
import hashlib
import json
import random
from time import perf_counter
import ghx
import indexed_multisymbol_entropy_research as indexed
import compact_frequency_entropy_research as f
import compact_dictionary_entropy_research as d

CASES=("ternary-skewed","context-64","uniform-256","shared-prefix-256")
def fixture(n,kind):
    rng=random.Random(921);k=3 if kind=="ternary-skewed" else 64 if kind=="context-64" else 256
    keys=[(0,b"[%d,1,0]"%i if kind!="shared-prefix-256" else
           b'[123456789,1,0,"common metadata '+str(i).encode()+b'"]') for i in range(k)]
    ids=list(range(k));prev=ids[-1]
    while len(ids)<n:
        if kind=="ternary-skewed":s=rng.randrange(1,3) if rng.randrange(100)==0 else 0
        elif kind=="context-64":s=((prev%4+1)%4)+4*rng.randrange(16)
        else:s=rng.randrange(k)
        ids.append(s);prev=s
    raw=b"".join(ghx.RECORD.pack(keys[i][0],len(keys[i][1]))+keys[i][1] for i in ids)
    return raw,ids,keys

def run(n,queries):
    for kind in CASES:
        raw,ids,keys=fixture(n,kind);digest=hashlib.sha256(raw).digest()
        options=indexed.candidates(raw);rng=random.Random(921)
        ordinals=[0,n-1]+[rng.randrange(n) for _ in range(queries-2)]
        for stride in indexed.STRIDES:
            prior=[];pairs=[]
            for original,info in options:
                if info["checkpoint_stride"]!=stride:continue
                parent,_=f.compact(original,len(raw))
                prior.append((len(parent),parent))
                item=d.compact(parent,len(raw))
                if item is not None:pairs.append((item[0],item[1],parent))
            baseline=min(prior)[0]
            wire,meta,parent=min(pairs,key=lambda p:len(p[0]))
            selected=47 if len(wire)<baseline else 46
            start=perf_counter()
            view=d.View(wire,len(raw)) if selected==47 else f.View(min(prior)[1],len(raw))
            parse=perf_counter()-start;start=perf_counter()
            view.verify(digest);verify=perf_counter()-start;start=perf_counter()
            for i in ordinals:
                if view.record_at(i)!=keys[ids[i]]:raise ValueError("lookup mismatch")
            lookup=perf_counter()-start
            if d.decode(wire,len(raw))!=raw:raise ValueError("dictionary inverse mismatch")
            best=min(len(wire),baseline)
            print(json.dumps(dict(fixture=kind,notes=n,distinct=len(keys),stride=stride,
                tag46_best_bytes=baseline,tag47_best_bytes=len(wire),paired_tag46_bytes=len(parent),
                selected=selected,best_bytes=best,saved_bytes=baseline-best,bits_per_note=8*best/n,
                dictionary=meta,verified=True,record_sha256=digest.hex(),queries=queries,
                parse_seconds=parse,verify_seconds=verify,mean_lookup_us=lookup*1e6/queries)),flush=True)
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--notes",type=int,default=20000)
    p.add_argument("--queries",type=int,default=200);a=p.parse_args()
    if not 256<=a.notes<=100000 or not 2<=a.queries<=10000:p.error("bounded research limits")
    run(a.notes,a.queries)
if __name__=="__main__":main()
