"""Measure storage/access tradeoffs for checkpoint-indexed entropy.

Block payload sizes, not full archives; the index is charged in full.
"""
import argparse
import hashlib
import json
import random
from time import perf_counter
import ghx
import binary_symbol_entropy_research as binary
import indexed_binary_entropy_research as indexed

CASES=("skewed","uniform","rare","alternating")
def fixture(n,kind):
    rng=random.Random(921);ids=bytearray()
    for i in range(n):
        if kind=="rare":bit=int(i==n-1)
        elif kind=="alternating":bit=i%2
        elif kind=="uniform":bit=rng.getrandbits(1)
        else:bit=int(rng.randrange(100)==0)
        ids.append(bit)
    ids[0]=0;ids[-1]=1
    keys=((0,b"[0,1,0]"),(2,b"[1,1,0]"))
    raw=b"".join(ghx.RECORD.pack(keys[i][0],len(keys[i][1]))+keys[i][1] for i in ids)
    return raw,ids,keys

def run(n,queries,cases):
    for kind in cases:
        raw,ids,keys=fixture(n,kind);digest=hashlib.sha256(raw).hexdigest()
        start=perf_counter();old=binary.candidates(raw)
        best=min(len(w) for w,_ in old)
        stored=min(len(w) for w,m in old if m["outer_codec"]==0)
        options=indexed.candidates(raw);encode_time=perf_counter()-start
        rng=random.Random(127)
        ordinals=[0,n-1]+[rng.randrange(n) for _ in range(queries-2)]
        for stride in indexed.STRIDES:
            payload,m=min(((w,m) for w,m in options if m["checkpoint_stride"]==stride),
                          key=lambda pair:len(pair[0]))
            start=perf_counter();view=indexed.View(payload,len(raw));parse=perf_counter()-start
            start=perf_counter();decoded=view.verify();verify=perf_counter()-start
            if hashlib.sha256(decoded).hexdigest()!=digest:raise ValueError("record digest")
            del decoded
            start=perf_counter()
            for ordinal in ordinals:
                if view.record_at(ordinal)!=keys[ids[ordinal]]:raise ValueError("ordinal mismatch")
            elapsed=perf_counter()-start
            steps=[i%stride+1 for i in ordinals]
            print(json.dumps(dict(fixture=kind,notes=n,record_sha256=digest,verified=True,
                stride=stride,checkpoint_bytes=m["checkpoint_bytes"],
                entropy_unindexed_best_bytes=best,entropy_unindexed_stored_bytes=stored,
                indexed_payload_bytes=len(payload),indexed_payload_bits_per_note=8*len(payload)/n,
                overhead_vs_stored_bytes=len(payload)-stored,
                query_count=len(ordinals),mean_symbol_steps=sum(steps)/len(steps),
                observed_max_symbol_steps=max(steps),guaranteed_max_symbol_steps=stride,
                parse_seconds=parse,full_verify_seconds=verify,
                mean_verified_lookup_us=elapsed*1e6/len(ordinals),
                candidate_search_seconds=encode_time),sort_keys=True),flush=True)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--notes",type=int,default=20000)
    p.add_argument("--queries",type=int,default=1000);p.add_argument("--cases",nargs="+",choices=CASES,default=CASES)
    a=p.parse_args()
    if not 2<=a.notes<=100000 or not 2<=a.queries<=10000:p.error("bounded research limits")
    run(a.notes,a.queries,a.cases)
if __name__=="__main__":main()
