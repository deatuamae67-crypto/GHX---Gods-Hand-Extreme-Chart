"""Compare compact and fixed nine-byte indexes at identical entropy bodies."""
import argparse
import hashlib
import json
import random
from time import perf_counter
import indexed_binary_entropy_benchmark as fixtures
import indexed_binary_entropy_research as old
import compact_entropy_index_research as compact

def run(n,queries,cases):
    for kind in cases:
        raw,ids,keys=fixtures.fixture(n,kind);digest=hashlib.sha256(raw).hexdigest()
        options=old.candidates(raw);rng=random.Random(127)
        ordinals=[0,n-1]+[rng.randrange(n) for _ in range(queries-2)]
        for stride in old.STRIDES:
            previous=[(w,m) for w,m in options if m["checkpoint_stride"]==stride]
            pairs=[]
            for w,m in previous:
                payload,meta=compact.compact(w,len(raw));pairs.append((payload,meta,w))
            payload,meta,wire=min(pairs,key=lambda p:len(p[0]))
            baseline=min(len(w) for w,_ in previous)
            start=perf_counter();view=compact.View(payload,len(raw));parse=perf_counter()-start
            start=perf_counter();decoded=view.verify();verify=perf_counter()-start
            if hashlib.sha256(decoded).hexdigest()!=digest:raise ValueError("record digest")
            del decoded
            prior=old.View(wire,len(raw));prior.verify()
            def measure(v):
                start=perf_counter()
                for ordinal in ordinals:
                    if v.record_at(ordinal)!=keys[ids[ordinal]]:raise ValueError("ordinal mismatch")
                return (perf_counter()-start)*1e6/len(ordinals)
            a=measure(prior);b=measure(view)
            print(json.dumps(dict(fixture=kind,notes=n,stride=stride,verified=True,
                record_sha256=digest,queries=len(ordinals),old_best_payload_bytes=baseline,
                paired_old_payload_bytes=len(wire),compact_payload_bytes=len(payload),
                old_checkpoint_bytes=meta["original_checkpoint_bytes"],
                compact_checkpoint_bytes=meta["checkpoint_bytes"],
                checkpoint_width_bits=meta["checkpoint_width_bits"],
                saved_bytes=baseline-len(payload),paired_saved_bytes=meta["saved_bytes"],
                compact_payload_bits_per_note=8*len(payload)/n,
                old_lookup_us=a,compact_lookup_us=b,parse_seconds=parse,
                full_verify_seconds=verify,guaranteed_max_symbol_steps=stride),sort_keys=True),flush=True)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--notes",type=int,default=20000)
    p.add_argument("--queries",type=int,default=1000)
    p.add_argument("--cases",nargs="+",choices=fixtures.CASES,default=fixtures.CASES);a=p.parse_args()
    if not 2<=a.notes<=100000 or not 2<=a.queries<=10000:p.error("bounded research limits")
    run(a.notes,a.queries,a.cases)
if __name__=="__main__":main()
