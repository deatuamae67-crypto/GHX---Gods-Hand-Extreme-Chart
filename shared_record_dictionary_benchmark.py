"""Whole-file accounting versus actual current native Absolute."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
from time import perf_counter
import ghx
import ghx_grouped as grouped
import redundancy_benchmark as fixtures
import shared_record_dictionary_research as research
import validate_paged

CASES=(*fixtures.CASES,"repeated-vocabulary")

def fixture(path,n,kind):
    if kind!="repeated-vocabulary":return fixtures.fixture(path,n,kind)
    # Long exact records, repeated in a deterministic irregular order across
    # multiple blocks. Independent explicit stream digest, no multiplicities.
    vocabulary=[('[%d,%d,0,"%s"]'%(i*7,i%4,hashlib.sha256(str(i).encode()).hexdigest())).encode() for i in range(64)]
    import random
    rng=random.Random(921);h=hashlib.sha256()
    with path.open("wb") as out:
        out.write(b'{"song":{"notes":[{"sectionNotes":[')
        for i in range(n):
            note=vocabulary[rng.randrange(len(vocabulary))]
            if i:out.write(b",")
            out.write(note);h.update(ghx.RECORD.pack(0,len(note)));h.update(note)
        out.write(b"]}]}}")
    return h.hexdigest()

def run(binary,n,target,cases):
    with tempfile.TemporaryDirectory(prefix="ghx-shared-dict-") as tmp:
        root=Path(tmp);src=root/"src"
        for kind in cases:
            expected=fixture(src,n,kind);ordinary=root/"absolute.ghx";group=root/"group.ghx";start=perf_counter()
            subprocess.run([str(binary),"pack",str(src),str(ordinary),"--profile","absolute","--block-size",str(target),
                "--page-rows","16","--compact-blocks","--max-notes",str(n),"--workers","4"],check=True,capture_output=True,timeout=1800)
            report=validate_paged.validate(ordinary,n)
            if report["record_sha256"]!=expected:raise ValueError("baseline digest")
            grouped.reframe(ordinary,group,(64,),n,True);packed=perf_counter()
            a,b=(research.evaluate(path,n) for path in (ordinary,group))
            if a["record_sha256"]!=expected or b["record_sha256"]!=expected:raise ValueError("research digest")
            baseline=min(a["source_bytes"],b["source_bytes"]);best=min(a["best_bytes"],b["best_bytes"])
            print(json.dumps(dict(fixture=kind,notes=n,block_target=target,existing_bytes=baseline,best_bytes=best,
                saved_bytes=baseline-best,beats_existing=best<baseline,ordinary=a,grouped=b,
                pack_seconds=packed-start,research_seconds=perf_counter()-packed,verified=True)),flush=True)
            ordinary.unlink();group.unlink()

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--native",required=True,type=Path)
    p.add_argument("--notes",type=int,default=20000);p.add_argument("--block-target",type=int,default=65536)
    p.add_argument("--cases",nargs="+",choices=CASES,default=CASES);a=p.parse_args()
    if not 1<=a.notes<=100000 or not 1<=a.block_target<=ghx.MAX_BLOCK:p.error("bounded research limits")
    run(a.native.resolve(),a.notes,a.block_target,a.cases)
if __name__=="__main__":main()
