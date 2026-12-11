"""Actual indexed multisymbol payload sizes and selective lookup cost."""
import argparse
import hashlib
import json
import random
from pathlib import Path
import tempfile
from time import perf_counter
import ghx
import multisymbol_entropy_benchmark as fixtures
import multisymbol_entropy_research as multi
import indexed_multisymbol_entropy_research as indexed

def run(n,queries,cases):
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/"source.json"
        for kind in cases:
            expected=fixtures.fixture(path,n,kind);raw=bytearray();notes=[]
            def emit(section,note):
                key=ghx.encode_json(note).encode("utf-8")
                raw.extend(ghx.RECORD.pack(section,len(key))+key);notes.append((section,key))
            with path.open(encoding="utf-8") as f:ghx.parse_chart(f,emit)
            raw=bytes(raw);digest=hashlib.sha256(raw).digest()
            if digest.hex()!=expected or len(notes)!=n:raise ValueError("fixture identity")
            original=multi.candidates(raw)
            baseline=min(len(w) for w,_ in original)
            stored=min(len(w) for w,m in original if m["outer_codec"]==0)
            start=perf_counter();options=indexed.candidates(raw);encode=perf_counter()-start
            rng=random.Random(921);ordinals=[0,n-1]+[rng.randrange(n) for _ in range(queries-2)]
            for stride in indexed.STRIDES:
                wire,m=min(((w,m) for w,m in options if m["checkpoint_stride"]==stride),key=lambda p:len(p[0]))
                start=perf_counter();view=indexed.View(wire,len(raw));parse=perf_counter()-start
                start=perf_counter();view.verify(digest);verify=perf_counter()-start
                start=perf_counter()
                for i in ordinals:
                    if view.record_at(i)!=notes[i]:raise ValueError("ordinal mismatch")
                elapsed=perf_counter()-start
                print(json.dumps(dict(fixture=kind,notes=n,distinct=m["distinct"],stride=stride,
                    unindexed_best_bytes=baseline,unindexed_stored_bytes=stored,
                    indexed_payload_bytes=len(wire),checkpoint_bytes=m["checkpoint_bytes"],
                    indexed_bits_per_note=8*len(wire)/n,context_bits=m["context_bits"],
                    guaranteed_max_symbol_steps=stride,queries=len(ordinals),record_sha256=expected,
                    verified=True,parse_seconds=parse,streaming_verify_seconds=verify,
                    candidate_search_seconds=encode,mean_lookup_us=elapsed*1e6/len(ordinals)),sort_keys=True),flush=True)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--notes",type=int,default=20000)
    p.add_argument("--queries",type=int,default=500)
    p.add_argument("--cases",nargs="+",choices=fixtures.CASES,default=fixtures.CASES);a=p.parse_args()
    if not 256<=a.notes<=100000 or not 2<=a.queries<=10000:p.error("bounded research limits")
    run(a.notes,a.queries,a.cases)
if __name__=="__main__":main()
