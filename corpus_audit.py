"""Streaming lossless audit of local JSON/THR charts; never modifies inputs."""
import argparse
from decimal import Decimal
import hashlib
from itertools import zip_longest
import json
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
from time import perf_counter

import ghx
import ghx_paged as paged
import ghx_grouped as grouped
import ghx_thr as thr
import train_models
import validate_ghx
import validate_paged


def require(ok,message):
    if not ok:raise ValueError(message)


def add_record(digest,section,note):
    data=ghx.encode_json(note).encode()
    digest.update(ghx.RECORD.pack(section,len(data)));digest.update(data)


def source_signature(path,part,limit):
    digest=hashlib.sha256();count=0
    def add(section,note):
        nonlocal count
        count+=1;require(count<=limit,"source note budget exceeded")
        add_record(digest,section,note)
    if path.suffix.lower()==".thr":
        with thr.ThrReader(path,part,limit) as reader:
            for section,note in reader.records():add(section,note)
            require(count==reader.total,"THR source count mismatch")
            chart=reader.chart
    elif path.suffix.lower()==".json":
        require(part==0,"part selection applies only to THR")
        with path.open(encoding="utf-8") as f:chart=ghx.parse_chart(f,add)
    else:raise ValueError("supported input extensions: .json, .thr")
    return count,digest.hexdigest(),chart


def exact_values(a,b):
    # THR may change decimal spelling, but must not round values or
    # lose negative zero. Boolean values are not numeric metadata.
    if type(a) in (int,Decimal) and type(b) in (int,Decimal):
        x,y=Decimal(a),Decimal(b)
        return x==y and (x!=0 or x.is_signed()==y.is_signed())
    if type(a) is not type(b):return False
    if isinstance(a,list):return len(a)==len(b) and all(exact_values(x,y) for x,y in zip(a,b))
    if isinstance(a,dict):return a.keys()==b.keys() and all(exact_values(x,b[k]) for k,x in a.items())
    return a==b


def native_check(binary,path,limit,expected,count):
    start=perf_counter()
    report=json.loads(subprocess.run([str(binary),"validate",str(path),"--max-notes",str(limit)],
                          check=True,capture_output=True).stdout)
    require(report["actual_notes"]==count,"native count mismatch")
    h=hashlib.sha256()
    with tempfile.TemporaryFile() as err:
        with subprocess.Popen([str(binary),"records",str(path),"--max-notes",str(limit)],
                              stdout=subprocess.PIPE,stderr=err) as proc:
            for chunk in iter(lambda:proc.stdout.read(1<<20),b""):h.update(chunk)
            code=proc.wait()
        if code:
            err.seek(0)
            raise ValueError("native records failed: "+err.read(8192).decode(errors="replace"))
    require(h.hexdigest()==expected,"native raw-record digest mismatch")
    return perf_counter()-start


def audit_archive(path,signature,limit,native=None):
    count,digest,chart=signature;start=perf_counter()
    with path.open("rb") as f:magic,rev=ghx.HEADER.unpack(ghx.exact_read(f,8))
    require(magic==b"GHX1" and rev in (1,2,3,4,5,6,7,8),"invalid archive revision")
    if rev>=3:
        report=validate_paged.validate(path,limit)
        actual=report["record_sha256"]
        cls=paged.PagedReader
    else:
        report=validate_ghx.validate(path,limit)
        cls=ghx.Reader
        h=hashlib.sha256()
        with cls(path) as r:
            for i in range(len(r.offsets)):
                codec,n,size,checksum,payload=r.block_payload(i)
                raw=validate_ghx.decode(codec,payload,size)
                require(ghx.digest(raw)==checksum,"independent block digest mismatch")
                h.update(raw)
        actual=h.hexdigest()
    require(report["actual_notes"]==count and actual==digest,"ordered record digest/count mismatch")
    with cls(path) as r:
        require(ghx.encode_json(r.chart)==ghx.encode_json(chart),"chart skeleton mismatch")
        blocks=len(r.offsets)
    result={"format":"GHX","revision":rev,"bytes":path.stat().st_size,"notes":count,"blocks":blocks,
            "record_sha256":actual,"verified":True,"verification_seconds":perf_counter()-start}
    if native is not None:result["native_validation_seconds"]=native_check(native,path,limit,digest,count)
    return result


def compare_thr(flat,dest,method,limit):
    start=perf_counter()
    try:
        thr.export_thr(flat,dest,max_notes=limit,method=method)
    except ValueError as exc:
        # A rejection is not a comparable result, nor proof that all
        # THR implementations lack this feature. Preserve the reason.
        return {"format":"THR","method":method,"comparable":False,"reason":str(exc)}
    with ghx.Reader(flat) as source,thr.ThrReader(dest,0,limit) as target:
        if not exact_values(source.chart,target.chart):
            return {"format":"THR","method":method,"comparable":False,
                    "reason":"export changes chart metadata"}
        missing=object();total=0
        for a,b in zip_longest(source.records(limit),target.records(),fillvalue=missing):
            require(a is not missing and b is not missing,"THR export record count mismatch")
            require(a[0]==b[0] and exact_values(a[1],b[1]),"THR export record value mismatch")
            total+=1
        require(total==source.total==target.total,"THR export count mismatch")
    return {"format":"THR","method":method,"comparable":True,"notes":total,
            "bytes":dest.stat().st_size,"seconds":perf_counter()-start,"verified":True,
            "comparison":"exact numeric values, order, duplicates and metadata; not JSON token spelling"}


def audit(source,profiles=("fast",),block_targets=(1<<20,),limit=ghx.DEFAULT_LIMIT,
          part=0,native=None,compare_thrs=True,workdir=None,section_targets=(),group_targets=()):
    section_targets=tuple(section_targets);group_targets=tuple(group_targets)
    require(all(type(x) is int and x in (16,64,256) for x in group_targets),"invalid group targets")
    require(len(set(group_targets))==len(group_targets),"duplicate group targets")
    group_targets=sorted(group_targets)
    require(all(type(x) is int and 1<=x<=4096 for x in section_targets),"invalid section targets")
    require(len(set(section_targets))==len(section_targets),"duplicate section targets")
    source=Path(source).resolve();original=train_models.fingerprint(source)
    signature=source_signature(source,part,limit);count,digest,chart=signature
    rows=[]
    with tempfile.TemporaryDirectory(prefix="ghx-corpus-",dir=workdir) as tmp:
        root=Path(tmp)
        def group_candidates(path,profile,target,base,section_rows=0):
            for width in group_targets:
                dest=root/"group-candidate.ghx";start=perf_counter()
                result=grouped.reframe(path,dest,(width,),limit,True)
                require(result["actual_notes"]==count,"grouped count mismatch")
                row=audit_archive(dest,signature,limit,native)
                require(row["revision"]==8 and row["bytes"]==result["bytes"],"grouped candidate mismatch")
                rows.append(dict(row,profile=profile,block_target=target,
                                 base_revision=base,section_rows=section_rows,
                                 directory_groups=width,operation="grouped",seconds=perf_counter()-start))
                dest.unlink()
        for profile in profiles:
            for target in block_targets:
                flat=root/"flat.ghx";p3=root/"paged.ghx";p4=root/"compact.ghx";selected=root/"trained.ghx"
                start=perf_counter()
                if source.suffix.lower()==".thr":
                    n=thr.import_thr(source,flat,part,profile,target,False,limit,True)
                else:n=ghx.pack(source,flat,profile,target,False,True,limit)
                require(n==count,"pack count mismatch")
                seconds=perf_counter()-start
                result=audit_archive(flat,signature,limit,native)
                rows.append(dict(result,profile=profile,block_target=target,operation="pack",seconds=seconds))
                for operation,fn,src,dst in (
                    ("page",paged.convert,flat,p3),("compact",paged.reframe,p3,p4),
                    ("train",lambda s,d,**kw:train_models.train(s,d,force=True,**kw),p4,selected)):
                    start=perf_counter();fn(src,dst,max_notes=limit);seconds=perf_counter()-start
                    rows.append(dict(audit_archive(dst,signature,limit,native),profile=profile,
                                     block_target=target,operation=operation,seconds=seconds))
                group_candidates(p4,profile,target,4)
                group_candidates(selected,profile,target,5)
                if section_targets:
                    # Reconstruct only the selected THR part, with explicit notes.
                    # JSON inputs are read directly; inputs are never modified.
                    section_source=source
                    if source.suffix.lower()==".thr":
                        section_source=root/"selected-part.json"
                        ghx.unpack(flat,section_source,limit)
                        reconstructed=source_signature(section_source,0,limit)
                        require(reconstructed[:2]==signature[:2] and
                                ghx.encode_json(reconstructed[2])==ghx.encode_json(chart),
                                "selected THR part reconstruction mismatch")
                    for width in section_targets:
                        p6=root/"section-paged.ghx";p7=root/"combined.ghx"
                        start=perf_counter()
                        n=paged.pack(section_source,p6,profile,target,256,False,limit,
                                     False,True,width)
                        require(n==count,"section pack count mismatch")
                        elapsed=perf_counter()-start
                        result=audit_archive(p6,signature,limit,native)
                        require(result["revision"]==6,"expected revision 6")
                        rows.append(dict(result,profile=profile,block_target=target,
                                         section_rows=width,operation="section-pack",seconds=elapsed))
                        start=perf_counter()
                        training=train_models.train(p6,p7,limit,force=True)
                        elapsed=perf_counter()-start
                        result=audit_archive(p7,signature,limit,native)
                        require(result["revision"]==7 and result["bytes"]==training["candidate_bytes"],
                                "expected full revision 7 candidate")
                        rows.append(dict(result,profile=profile,block_target=target,
                                         section_rows=width,operation="combined-train",seconds=elapsed))
                        group_candidates(p6,profile,target,6,width)
                        group_candidates(p7,profile,target,7,width)
                        p6.unlink();p7.unlink()
                    if section_source!=source:section_source.unlink()
                if compare_thrs and not any(x["format"]=="THR" for x in rows):
                    for method in (0,8,14,93):
                        if method==93 and ghx.zstd is None:
                            rows.append({"format":"THR","method":93,"comparable":False,"reason":"Zstandard unavailable"})
                            continue
                        dest=root/"comparison.thr"
                        rows.append(compare_thr(flat,dest,method,limit))
                        dest.unlink(missing_ok=True)
                for path in (flat,p3,p4,selected):path.unlink()
    require(train_models.fingerprint(source)==original,"input changed during audit")
    best=min((x for x in rows if x["format"]=="GHX"),key=lambda x:x["bytes"])
    comparable=[x for x in rows if x["format"]=="THR" and x.get("comparable")]
    best_thr=min(comparable,key=lambda x:x["bytes"]) if comparable else None
    return {"source":str(source),"source_format":source.suffix.lower(),"source_sha256":original.hex(),
            "source_bytes":source.stat().st_size,"source_size_comparable":source.suffix.lower()==".json",
            "part":part,"notes":count,"record_sha256":digest,"results":rows,
            "best_ghx":best,"best_thr":best_thr,
            "ghx_smaller_than_best_thr":best["bytes"]<best_thr["bytes"] if best_thr else None,
            "environment":{"python":platform.python_version(),"platform":platform.platform()},
            "verified":True,"input_unchanged":True}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("sources",nargs="+",type=Path)
    p.add_argument("--profiles",nargs="+",choices=ghx.PROFILES,default=["fast"])
    p.add_argument("--block-targets",nargs="+",type=int,default=[1<<20])
    p.add_argument("--section-targets",nargs="*",type=int,default=[128],
                   help="section page widths for revisions 6/7; empty disables")
    p.add_argument("--group-targets",nargs="*",type=int,default=[],help="opt-in revision 8 group widths 16/64/256")
    p.add_argument("--max-notes",type=int,default=ghx.DEFAULT_LIMIT)
    p.add_argument("--part",type=int,default=0);p.add_argument("--native",type=Path)
    p.add_argument("--no-thr",action="store_true");p.add_argument("--workdir",type=Path)
    a=p.parse_args()
    if not 0<=a.max_notes<2**64 or any(not 1<=n<=ghx.MAX_BLOCK for n in a.block_targets):p.error("invalid limits")
    if any(not 1<=x<=4096 for x in a.section_targets) or len(set(a.section_targets))!=len(a.section_targets):
        p.error("invalid or duplicate section targets")
    if any(x not in (16,64,256) for x in a.group_targets) or len(set(a.group_targets))!=len(a.group_targets):p.error("invalid or duplicate group targets")
    binary=a.native.resolve() if a.native else None
    failed=False
    for source in a.sources:
        try:
            print(json.dumps(audit(source,a.profiles,a.block_targets,a.max_notes,a.part,binary,not a.no_thr,a.workdir,a.section_targets,a.group_targets)),flush=True)
        except Exception as exc:
            failed=True;print(json.dumps({"source":str(source),"verified":False,"error":str(exc),
                                          "error_type":type(exc).__name__}),flush=True)
    try:
        import resource
        rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        print(json.dumps({"harness_peak_rss_bytes":rss if sys.platform=="darwin" else rss*1024,
                         "scope":"entire Python process; excludes children"}))
    except ImportError:
        print(json.dumps({"harness_peak_rss_bytes":None,"scope":"unavailable on this platform"}))
    if failed:raise SystemExit(1)

if __name__=="__main__":main()
