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
import ghx_grouped as grouped
import ghx_hierarchy as hierarchy
import train_models
import validate_paged
from scale_benchmark import fixture
from corpus_audit import audit_archive,source_signature


def run(n,block_size=1<<20,page_rows=256,train=False,native=None,workdir=None,group_width=0,section_rows=None):
    with tempfile.TemporaryDirectory(prefix="ghx-scale-",dir=workdir) as tmp:
        root=Path(tmp);source=root/"source.json";base=root/"base.ghx"
        start=perf_counter();expected=fixture(source,n);generation=perf_counter()-start
        sig=source_signature(source,0,n)
        if sig[0]!=n or sig[1]!=expected:raise ValueError("fixture digest mismatch")
        start=perf_counter();count=paged.pack(source,base,"fast",block_size,page_rows,True,n,False,True,section_rows)
        elapsed=perf_counter()-start
        if count!=n:raise ValueError("pack count mismatch")
        report=audit_archive(base,sig,n,native)
        report.update({"operation":"pack","notes":n,"source_bytes":source.stat().st_size,
                       "generation_seconds":generation,"pack_seconds":elapsed,
                       "profile":"fast","block_target":block_size,"page_rows":page_rows})
        print(json.dumps(report),flush=True)
        if group_width:
            dst=root/"grouped.ghx";start=perf_counter()
            selection=grouped.reframe(base,dst,(group_width,),n,True)
            result=audit_archive(dst,sig,n,native)
            print(json.dumps(dict(result,operation="grouped",seconds=perf_counter()-start,selection=selection)),flush=True)
            index=root/"grouped.ghxi";start=perf_counter();hierarchy.build(dst,index,n)
            report=hierarchy.verify(dst,index,n)
            if report["record_sha256"]!=expected:raise ValueError("hierarchy digest mismatch")
            # Sample exact raw-record query against independent sequential
            # block scan; count and bytes, not just timestamps, are compared.
            import hashlib
            lo=str(n);hi=str(n+128);actual=hashlib.sha256()
            stats=hierarchy.query(dst,index,lo,hi,actual.update,trusted=True,max_notes=n)
            truth=hashlib.sha256();matched=0
            with paged.PagedReader(dst) as r:
                for i in range(r.block_count):
                    codec,count,size,digest,payload=r.block_payload(i)
                    raw=r.decode_payload(codec,payload,size)
                    if ghx.digest(raw)!=digest:raise ValueError("query source hash mismatch")
                    p=0
                    while p<len(raw):
                        sec,length=ghx.RECORD.unpack_from(raw,p);end=p+8+length
                        note=ghx.decode_json(raw[p+8:end])
                        if int(lo)<=note[0]<int(hi):truth.update(raw[p:end]);matched+=1
                        p=end
            if actual.digest()!=truth.digest() or stats["notes"]!=matched:raise ValueError("hierarchy query mismatch")
            print(json.dumps(dict(operation="grouped-hierarchy",index_bytes=index.stat().st_size,
                seconds=perf_counter()-start,matched_notes=matched,stats=stats,verified=True)),flush=True)
            base=dst;report=result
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
    p.add_argument("--group-width",type=int,choices=(0,16,64,256),default=0)
    p.add_argument("--section-rows",type=int)
    p.add_argument("--train",action="store_true");p.add_argument("--native",type=Path)
    p.add_argument("--workdir",type=Path);a=p.parse_args()
    if not 1<=a.notes<2**64 or not 1<=a.block_size<=ghx.MAX_BLOCK or not 1<=a.page_rows<=4096:p.error("invalid limits")
    if a.section_rows is not None and not 1<=a.section_rows<=4096:p.error("invalid section rows")
    run(a.notes,a.block_size,a.page_rows,a.train,a.native.resolve() if a.native else None,a.workdir,a.group_width,a.section_rows)

if __name__=="__main__":main()
