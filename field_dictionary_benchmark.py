"""Compare exact hypothetical whole-file sizes against current Absolute (incl. 35)."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile
from time import perf_counter
import ghx
import ghx_grouped as grouped
import redundancy_benchmark as fixtures
import record_dictionary_research as gate
import field_dictionary_research as research
import validate_paged

def run(binary,n,cases):
    with tempfile.TemporaryDirectory(prefix="ghx-fields-") as tmp:
        root=Path(tmp);src=root/"src.json"
        for kind in cases:
            expected=fixtures.fixture(src,n,kind);ordinary=root/"absolute.ghx";group=root/"group.ghx"
            start=perf_counter()
            subprocess.run([str(binary),"pack",str(src),str(ordinary),"--profile","absolute","--block-size",str(ghx.MAX_BLOCK),
                "--page-rows","16","--compact-blocks","--max-notes",str(n)],check=True,capture_output=True,timeout=1200)
            report=validate_paged.validate(ordinary,n)
            if report["record_sha256"]!=expected:raise ValueError("baseline digest")
            grouped.reframe(ordinary,group,(64,),n,True);packed=perf_counter()
            a,b=(gate.evaluate(path,n,candidate_fn=research.candidates,tag=research.TAG) for path in (ordinary,group))
            if a["record_sha256"]!=expected or b["record_sha256"]!=expected:raise ValueError("research digest")
            baseline=min(a["source_bytes"],b["source_bytes"])
            # Retain exact original bytes when no blocks were replaced;
            # do not attribute incidental directory re-encoding to codec 36.
            proposed=min(x["hypothetical_bytes"] if x["stats"].get("replaced_blocks") else x["source_bytes"] for x in (a,b))
            print(json.dumps(dict(fixture=kind,notes=n,existing_bytes=baseline,hypothetical_bytes=proposed,
                saved_bytes=max(0,baseline-proposed),beats_existing=proposed<baseline,ordinary=a,grouped=b,
                pack_seconds=packed-start,research_seconds=perf_counter()-packed,verified=True)),flush=True)
            ordinary.unlink();group.unlink()

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--native",required=True,type=Path)
    p.add_argument("--notes",type=int,default=20000);p.add_argument("--cases",nargs="+",choices=fixtures.CASES,default=fixtures.CASES)
    a=p.parse_args()
    if not 1<=a.notes<=100000:p.error("bounded research: 1..100000 explicit notes")
    run(a.native.resolve(),a.notes,a.cases)
if __name__=="__main__":main()
