"""Measure whole GHX size, layered candidates and explicit ID cost."""
import argparse
import hashlib
import json
from pathlib import Path
import random
import subprocess
import tempfile
from time import perf_counter
import ghx
import ghx_grouped as grouped
import ghx_paged as paged
import validate_paged
import record_dictionary_research as base
import layered_record_dictionary_research as layered

CASES=("identical","binary-skewed","binary-uniform","irregular")
def fixture(path,n,kind):
    rng=random.Random(921);digest=hashlib.sha256()
    with path.open("wb") as out:
        out.write(b'{"song":{"notes":[{"sectionNotes":[')
        for i in range(n):
            if kind=="identical":note=b"[0,1,0]"
            elif kind=="binary-skewed":note=b"[1,1,0]" if rng.randrange(100)==0 else b"[0,1,0]"
            elif kind=="binary-uniform":note=b"[1,1,0]" if rng.getrandbits(1) else b"[0,1,0]"
            else:note=b"[%d,%d,%d]"%(i,rng.randrange(8),rng.randrange(1024))
            if i:out.write(b",")
            out.write(note);digest.update(ghx.RECORD.pack(0,len(note)));digest.update(note)
        out.write(b"]}]}}")
    return digest.hexdigest()

def run(native,n,cases,targets):
    with tempfile.TemporaryDirectory(prefix="ghx-layered-") as tmp:
        root=Path(tmp);src=root/"source.json"
        for kind in cases:
            expected=fixture(src,n,kind);results=[]
            for target in targets:
                dst=root/"absolute.ghx";group=root/"group.ghx";start=perf_counter()
                subprocess.run([str(native),"pack",str(src),str(dst),"--profile","absolute",
                    "--block-size",str(target),"--page-rows","16","--compact-blocks",
                    "--max-notes",str(n),"--workers","4"],check=True,capture_output=True,timeout=1800)
                grouped.reframe(dst,group,(64,),n,True)
                packed=perf_counter();reports=[]
                for path in (dst,group):
                    report=validate_paged.validate(path,n)
                    if report["record_sha256"]!=expected or report["actual_notes"]!=n:
                        raise ValueError("production digest")
                    found=base.evaluate(path,n,candidate_fn=layered.candidates,tag=layered.TAG)
                    if found["record_sha256"]!=expected or found["notes"]!=n:
                        raise ValueError("research digest")
                    reports.append(found)
                # Independently report the joint-key fixed-width representation.
                # This is a measurement, not an emitted alternate archive.
                totals=dict(rows=0,explicit_id_bits=0,dictionary_bytes=0,
                            body_bytes=0,empirical_zero_order_bits=0.0)
                ordered=hashlib.sha256()
                with paged.PagedReader(dst) as reader:
                    for i in range(reader.block_count):
                        codec,count,size,digest,payload=reader.block_payload(i)
                        raw=reader.decode_payload(codec,payload,size)
                        if ghx.digest(raw)!=digest:raise ValueError("metric block digest")
                        ordered.update(raw);m=layered.symbol_metrics(raw)
                        if m["rows"]!=count:raise ValueError("metric block count")
                        for k in totals:totals[k]+=m[k]
                if totals["rows"]!=n or ordered.hexdigest()!=expected:
                    raise ValueError("metric source identity")
                stages=dict(explicit_id_bits_per_note=totals["explicit_id_bits"]/n,
                            dictionary_bytes=totals["dictionary_bytes"],
                            uncompressed_body_bits_per_note=8*totals["body_bytes"]/n,
                            empirical_zero_order_bits_per_note=totals["empirical_zero_order_bits"]/n)
                baseline=min(r["source_bytes"] for r in reports)
                best=min(r["best_bytes"] for r in reports)
                row=dict(target=target,absolute_bytes=baseline,best_bytes=best,
                    absolute_bits_per_note=8*baseline/n,best_bits_per_note=8*best/n,
                    pack_seconds=packed-start,research_seconds=perf_counter()-packed,
                    reports=reports,representation_metrics=stages)
                results.append(row)
                print(json.dumps(dict(fixture=kind,notes=n,**row),sort_keys=True),flush=True)
                dst.unlink();group.unlink()
            baseline=min(r["absolute_bytes"] for r in results);best=min(r["best_bytes"] for r in results)
            print(json.dumps(dict(fixture=kind,notes=n,record_sha256=expected,verified=True,
                best_absolute_bytes=baseline,best_hypothetical_bytes=best,
                absolute_bits_per_note=8*baseline/n,best_bits_per_note=8*best/n),sort_keys=True),flush=True)
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--native",required=True,type=Path);p.add_argument("--notes",type=int,default=20000)
    p.add_argument("--cases",nargs="+",choices=CASES,default=CASES)
    p.add_argument("--targets",nargs="+",type=int,default=[65536,8388608]);a=p.parse_args()
    if not 1<=a.notes<=100000 or len(a.targets)>4 or any(not 1<=v<=ghx.MAX_BLOCK for v in a.targets):
        p.error("bounded research limits")
    run(a.native.resolve(),a.notes,a.cases,a.targets)
if __name__=="__main__":main()
