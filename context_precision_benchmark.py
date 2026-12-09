"""Compare contextual research, order-zero research and actual GHX costs."""
import argparse
import hashlib
import json
from pathlib import Path
import random
import tempfile
from time import perf_counter
import ghx
import ghx_grouped as grouped
import ghx_paged as paged
import redundancy_benchmark as base
import precision_benchmark
import precision_research
import context_precision_research as research

CASES=base.CASES+("skewed","correlated")

def correlated(path,n):
    rng=random.Random(479);h=hashlib.sha256()
    with path.open("wb") as out:
        out.write(b'{"song":{"notes":[{"sectionNotes":[')
        for i in range(n):
            lane=i%4;t=(i//4)*125;d=rng.choice((0,0,0,1,2,3,4)) if lane==0 else lane*25
            note=ghx.encode_json([t,lane,d,"kind"+str(lane)]).encode()
            if i:out.write(b",")
            out.write(note);h.update(ghx.RECORD.pack(0,len(note)));h.update(note)
        out.write(b']}]}}')
    return h.hexdigest()

def run(n,targets,kinds,exhaustive):
    with tempfile.TemporaryDirectory(prefix="ghx-context-precision-") as tmp:
        root=Path(tmp)
        for kind in kinds:
            src=root/"source.json"
            expected=correlated(src,n) if kind=="correlated" else precision_benchmark.skewed(src,n) if kind=="skewed" else base.fixture(src,n,kind)
            for target in targets:
                dest=root/"base.ghx";base.pack_focused(src,dest,target,n)
                paths=[("focused",dest)]
                if n<=2000:
                    compact=root/"absolute.ghx";wrapped=root/"grouped.ghx"
                    paged.pack(src,compact,"absolute",target,16,False,n,False,True)
                    grouped.reframe(compact,wrapped,(64,),n,True);paths.append(("absolute",wrapped))
                for label,path in paths:
                    start=perf_counter();zero=precision_research.evaluate(path,n);ctx=research.evaluate(path,n,exhaustive)
                    if zero["record_sha256"]!=expected or ctx["record_sha256"]!=expected:raise ValueError("source digest mismatch")
                    print(json.dumps({"fixture":kind,"notes":n,"block_target":target,"baseline":label,
                                      "source_bytes":ctx["source_bytes"],"order0_bytes":zero["selected_bytes"],
                                      "context_bytes":ctx["selected_bytes"],"context_stats":ctx["stats"],
                                      "seconds":perf_counter()-start,"record_sha256":expected,"published_archive":False}),flush=True)
                    path.unlink()
                if n<=2000:compact.unlink()

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--notes",type=int,default=20000)
    p.add_argument("--block-targets",nargs="+",type=int,default=[8388608]);p.add_argument("--cases",nargs="+",choices=CASES,default=CASES)
    p.add_argument("--exhaustive",action="store_true");a=p.parse_args()
    if not 1<=a.notes<=100000 or any(not 1<=x<=ghx.MAX_BLOCK for x in a.block_targets):p.error("invalid research bounds")
    run(a.notes,a.block_targets,a.cases,a.exhaustive)
if __name__=="__main__":main()
