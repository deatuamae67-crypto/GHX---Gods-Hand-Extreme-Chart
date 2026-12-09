"""Actual source archives versus hypothetical shared-model layouts."""
import argparse
import json
from pathlib import Path
import tempfile
from time import perf_counter
import ghx
import ghx_paged as paged
import ghx_grouped as grouped
import redundancy_benchmark as base
import precision_benchmark
import context_precision_benchmark as context
import shared_models_research as research

def run(n,targets,kinds,use_context):
    with tempfile.TemporaryDirectory(prefix="ghx-shared-models-") as tmp:
        root=Path(tmp)
        for kind in kinds:
            src=root/"source.json"
            expected=context.correlated(src,n) if kind=="correlated" else precision_benchmark.skewed(src,n) if kind=="skewed" else base.fixture(src,n,kind)
            for target in targets:
                dest=root/"base.ghx";base.pack_focused(src,dest,target,n)
                paths=[("focused",dest)]
                if n<=2000:
                    compact=root/"absolute.ghx";wrapped=root/"grouped.ghx"
                    paged.pack(src,compact,"absolute",target,16,False,n,False,True)
                    grouped.reframe(compact,wrapped,(64,),n,True);paths.append(("absolute",wrapped))
                for label,path in paths:
                    start=perf_counter();result=research.evaluate(path,n,use_context)
                    if result["record_sha256"]!=expected:raise ValueError("source digest mismatch")
                    print(json.dumps(dict(result,fixture=kind,block_target=target,baseline=label,context=use_context,
                                          seconds=perf_counter()-start)),flush=True);path.unlink()
                if n<=2000:compact.unlink()

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--notes",type=int,default=20000)
    p.add_argument("--block-targets",nargs="+",type=int,default=[8388608]);p.add_argument("--cases",nargs="+",choices=context.CASES,default=context.CASES)
    p.add_argument("--context",action="store_true");a=p.parse_args()
    if not 1<=a.notes<=100000 or any(not 1<=x<=ghx.MAX_BLOCK for x in a.block_targets):p.error("invalid research bounds")
    run(a.notes,a.block_targets,a.cases,a.context)
if __name__=="__main__":main()
