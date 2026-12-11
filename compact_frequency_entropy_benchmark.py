"""Measure complete indexed payload savings from frequency metadata only."""
import argparse
import hashlib
import json
from pathlib import Path
import random
import tempfile
from time import perf_counter
import ghx
import multisymbol_entropy_benchmark as fixtures
import indexed_multisymbol_entropy_research as indexed
import compact_frequency_entropy_research as compact

def run(n,queries,cases):
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/"source.json"
        for kind in cases:
            expected=fixtures.fixture(path,n,kind)
            # Synthetic fixture uses only integer JSON arrays.
            notes=[(0,json.dumps(note,separators=(",",":")).encode())
                   for note in json.loads(path.read_text())["song"]["notes"][0]["sectionNotes"]]
            raw=b"".join(ghx.RECORD.pack(s,len(note))+note for s,note in notes)
            digest=hashlib.sha256(raw).digest()
            if digest.hex()!=expected or len(notes)!=n:raise ValueError("fixture identity")
            original=indexed.candidates(raw);rng=random.Random(921)
            ordinals=[0,n-1]+[rng.randrange(n) for _ in range(queries-2)]
            for stride in indexed.STRIDES:
                options=[(w,m) for w,m in original if m["checkpoint_stride"]==stride]
                baseline=min(len(w) for w,m in options)
                pairs=[]
                for w,m in options:
                    item=compact.compact(w,len(raw))
                    if item is not None:pairs.append((item[0],item[1],w,m))
                wire,meta,old,info=min(pairs,key=lambda p:len(p[0]))
                start=perf_counter();view=compact.View(wire,len(raw));parse=perf_counter()-start
                start=perf_counter();view.verify(digest);verify=perf_counter()-start
                if compact.decode(wire,len(raw))!=raw:raise ValueError("independent inverse")
                start=perf_counter()
                for i in ordinals:
                    if view.record_at(i)!=notes[i]:raise ValueError("ordinal mismatch")
                elapsed=perf_counter()-start
                print(json.dumps(dict(fixture=kind,notes=n,distinct=info["distinct"],
                    stride=stride,old_best_payload_bytes=baseline,paired_old_payload_bytes=len(old),
                    compact_payload_bytes=len(wire),saved_bytes=baseline-len(wire),
                    bits_per_note=8*len(wire)/n,metadata=meta,queries=len(ordinals),
                    parse_seconds=parse,streaming_verify_seconds=verify,mean_lookup_us=elapsed*1e6/len(ordinals),
                    record_sha256=expected,verified=True),sort_keys=True),flush=True)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--notes",type=int,default=20000)
    p.add_argument("--queries",type=int,default=500)
    p.add_argument("--cases",nargs="+",choices=fixtures.CASES,default=fixtures.CASES);a=p.parse_args()
    if not 256<=a.notes<=100000 or not 2<=a.queries<=10000:p.error("bounded research limits")
    run(a.notes,a.queries,a.cases)
if __name__=="__main__":main()
