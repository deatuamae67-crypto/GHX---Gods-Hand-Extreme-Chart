"""Explicit-note scale regression, with independently generated ordered digest."""
import argparse
import json
from pathlib import Path
import platform
import sys
import tempfile
from time import perf_counter

import ghx
import ghx_paged as paged
import train_models
import validate_paged
from scale_benchmark import fixture
from corpus_audit import audit_archive,source_signature


def run(n,block_size=1<<20,page_rows=256,train=False,native=None,workdir=None):
    with tempfile.TemporaryDirectory(prefix="ghx-scale-",dir=workdir) as tmp:
        root=Path(tmp);source=root/"source.json";base=root/"base.ghx"
        start=perf_counter();expected=fixture(source,n);generation=perf_counter()-start
        sig=source_signature(source,0,n)
        if sig[0]!=n or sig[1]!=expected:raise ValueError("fixture digest mismatch")
        start=perf_counter();count=paged.pack(source,base,"fast",block_size,page_rows,True,n,False,True)
        elapsed=perf_counter()-start
        if count!=n:raise ValueError("pack count mismatch")
        report=audit_archive(base,sig,n,native)
        report.update({"operation":"pack","notes":n,"source_bytes":source.stat().st_size,
                       "generation_seconds":generation,"pack_seconds":elapsed,
                       "profile":"fast","block_target":block_size,"page_rows":page_rows})
        print(json.dumps(report),flush=True)
        if train:
            dst=root/"trained.ghx";start=perf_counter();trained=train_models.train(base,dst,n)
            elapsed=perf_counter()-start
            result=audit_archive(dst,sig,n,native)
            if result["bytes"]>report["bytes"]:raise ValueError("trained selection increased size")
            print(json.dumps(dict(result,operation="train",train_seconds=elapsed,selection=trained)),flush=True)
    try:
        import resource
        rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        peak=rss if sys.platform=="darwin" else rss*1024
    except ImportError:peak=None
    print(json.dumps({"platform":platform.platform(),"python":platform.python_version(),
                      "harness_peak_rss_bytes":peak,"scope":"entire Python process; excludes children",
                      "synthetic":True,"verified":True}),flush=True)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--notes",type=int,default=1000000)
    p.add_argument("--block-size",type=int,default=1<<20);p.add_argument("--page-rows",type=int,default=256)
    p.add_argument("--train",action="store_true");p.add_argument("--native",type=Path)
    p.add_argument("--workdir",type=Path);a=p.parse_args()
    if not 1<=a.notes<2**64 or not 1<=a.block_size<=ghx.MAX_BLOCK or not 1<=a.page_rows<=4096:p.error("invalid limits")
    run(a.notes,a.block_size,a.page_rows,a.train,a.native.resolve() if a.native else None,a.workdir)

if __name__=="__main__":main()
