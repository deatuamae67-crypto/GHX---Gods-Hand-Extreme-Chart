"""Compare exact hypothetical whole-file costs against real existing GHX."""
import argparse
import hashlib
import json
from pathlib import Path
import random
import tempfile
from time import perf_counter
import ghx
import ghx_paged as paged
import ghx_grouped as grouped
import redundancy_benchmark as baseline
import precision_research as research

def skewed(path,n):
    h=hashlib.sha256();rng=random.Random(437)
    with path.open("wb") as out:
        out.write(b'{"song":{"notes":[{"sectionNotes":[')
        for i in range(n):
            note=b'[0,1,0,"Normal"]' if rng.randrange(1000) else b'[0,3,1,"Rare"]'
            if i:out.write(b",")
            out.write(note);h.update(ghx.RECORD.pack(0,len(note)));h.update(note)
        out.write(b']}]}}')
    return h.hexdigest()

def run(n,targets,kinds):
    with tempfile.TemporaryDirectory(prefix="ghx-precision-") as tmp:
        root=Path(tmp)
        for kind in kinds:
            src=root/"source.json";expected=skewed(src,n) if kind=="skewed" else baseline.fixture(src,n,kind)
            for target in targets:
                dest=root/"base.ghx";baseline.pack_focused(src,dest,target,n)
                start=perf_counter();result=research.evaluate(dest,n)
                if result["record_sha256"]!=expected:raise ValueError("source record mismatch")
                result.update(fixture=kind,block_target=target,seconds=perf_counter()-start,baseline="focused")
                print(json.dumps(result),flush=True);dest.unlink()
                if n<=2000:
                    compact=root/"absolute.ghx";dest=root/"grouped.ghx"
                    paged.pack(src,compact,"absolute",target,16,False,n,False,True)
                    grouped.reframe(compact,dest,(64,),n,True)
                    result=research.evaluate(dest,n)
                    if result["record_sha256"]!=expected:raise ValueError("absolute record mismatch")
                    print(json.dumps(dict(result,fixture=kind,block_target=target,baseline="absolute")),flush=True)
                    compact.unlink();dest.unlink()

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--notes",type=int,default=20000)
    p.add_argument("--block-targets",nargs="+",type=int,default=[65536,8388608])
    p.add_argument("--cases",nargs="+",choices=baseline.CASES+("skewed",),default=baseline.CASES+("skewed",))
    a=p.parse_args()
    if not 1<=a.notes<=100000 or any(not 1<=x<=ghx.MAX_BLOCK for x in a.block_targets):p.error("invalid research bounds")
    run(a.notes,a.block_targets,a.cases)
if __name__=="__main__":main()
