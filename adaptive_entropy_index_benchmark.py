"""Compare compact versus adaptive metadata at fixed random-access stride."""
import argparse
import hashlib
import json
import random
from time import perf_counter
import indexed_binary_entropy_benchmark as fixtures
import compact_entropy_index_research as compact
import adaptive_entropy_index_research as adaptive

def run(n,queries,cases):
    for kind in cases:
        raw,ids,keys=fixtures.fixture(n,kind);digest=hashlib.sha256(raw).hexdigest()
        options=compact.candidates(raw);rng=random.Random(127)
        ordinals=[0,n-1]+[rng.randrange(n) for _ in range(queries-2)]
        for stride in compact.STRIDES:
            prior=[(w,m) for w,m in options if m["checkpoint_stride"]==stride]
            baseline=min(len(w) for w,_ in prior)
            pairs=[]
            for wire,_ in prior:
                result=adaptive.adapt(wire,len(raw))
                if result is not None:
                    payload,meta=result;pairs.append((payload,meta,wire))
            if not pairs:raise ValueError("no adaptive candidates")
            payload,meta,old=min(pairs,key=lambda item:len(item[0]))
            v=adaptive.View(payload,len(raw));start=perf_counter();decoded=v.verify();verify=perf_counter()-start
            if hashlib.sha256(decoded).hexdigest()!=digest:raise ValueError("record digest")
            del decoded
            previous=compact.View(old,len(raw));previous.verify()
            def measure(view):
                start=perf_counter()
                for ordinal in ordinals:
                    if view.record_at(ordinal)!=keys[ids[ordinal]]:raise ValueError("ordinal mismatch")
                return (perf_counter()-start)*1e6/len(ordinals)
            a=measure(previous);b=measure(v)
            best=min(baseline,len(payload))
            print(json.dumps(dict(fixture=kind,notes=n,stride=stride,verified=True,
                record_sha256=digest,queries=len(ordinals),compact_best_bytes=baseline,
                adaptive_bytes=len(payload),best_bytes=best,
                gain_bytes=baseline-best,best_bits_per_note=8*best/n,
                paired_compact_bytes=len(old),metadata=meta,
                compact_lookup_us=a,adaptive_lookup_us=b,full_verify_seconds=verify,
                guaranteed_max_symbol_steps=stride),sort_keys=True),flush=True)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--notes",type=int,default=20000)
    p.add_argument("--queries",type=int,default=1000)
    p.add_argument("--cases",nargs="+",choices=fixtures.CASES,default=fixtures.CASES);a=p.parse_args()
    if not 2<=a.notes<=100000 or not 2<=a.queries<=10000:p.error("bounded research limits")
    run(a.notes,a.queries,a.cases)
if __name__=="__main__":main()
