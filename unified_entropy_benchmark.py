"""Consolidated candidates versus actual native Absolute archives."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
from time import perf_counter
import ghx
import ghx_grouped as grouped
import ghx_paged as paged
import redundancy_benchmark as base
import precision_benchmark
import context_precision_benchmark as context
import unified_entropy_research as research
import validate_paged

def run(n,targets,kinds,native,use_context):
    with tempfile.TemporaryDirectory(prefix="ghx-unified-entropy-") as tmp:
        root=Path(tmp)
        for kind in kinds:
            src=root/"source.json"
            expected=context.correlated(src,n) if kind=="correlated" else precision_benchmark.skewed(src,n) if kind=="skewed" else base.fixture(src,n,kind)
            for target in targets:
                original=root/"absolute.ghx";dest=root/"grouped.ghx";start=perf_counter()
                if native:
                    subprocess.run([str(native),"pack",str(src),str(original),"--profile","absolute","--block-size",str(target),
                                    "--page-rows","16","--compact-blocks","--max-notes",str(n)],check=True,capture_output=True)
                else:paged.pack(src,original,"absolute",target,16,False,n,False,True)
                original_report=validate_paged.validate(original,n)
                grouped.reframe(original,dest,(64,),n,True)
                if original_report["record_sha256"]!=expected:raise ValueError("absolute source digest mismatch")
                original_bytes=original.stat().st_size;start_research=perf_counter()
                result=research.evaluate(dest,n,use_context)
                if result["record_sha256"]!=expected:raise ValueError("research source digest mismatch")
                # Ordinary compact Absolute may have lower structural overhead.
                result["ungrouped_absolute_bytes"]=original_bytes
                result["best_existing_bytes"]=min(original_bytes,result["source_bytes"])
                result["overall_best_bytes"]=min(original_bytes,result["best_bytes"])
                result["beats_existing"]=result["best_bytes"]<result["best_existing_bytes"]
                result.update(fixture=kind,block_target=target,baseline="native-absolute" if native else "python-absolute",
                              pack_seconds=start_research-start,research_seconds=perf_counter()-start_research)
                print(json.dumps(result),flush=True);original.unlink();dest.unlink()

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--notes",type=int,default=20000)
    p.add_argument("--block-targets",nargs="+",type=int,default=[8388608]);p.add_argument("--cases",nargs="+",choices=context.CASES,default=context.CASES)
    p.add_argument("--native",type=Path);p.add_argument("--no-context",action="store_true");a=p.parse_args()
    if not 1<=a.notes<=100000 or any(not 1<=x<=ghx.MAX_BLOCK for x in a.block_targets):p.error("invalid research bounds")
    run(a.notes,a.block_targets,a.cases,a.native.resolve() if a.native else None,not a.no_context)
if __name__=="__main__":main()
