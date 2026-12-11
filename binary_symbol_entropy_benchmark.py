"""Measure direct entropy representation vs production Absolute."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
from time import perf_counter
import ghx
import ghx_paged as paged
import ghx_grouped as grouped
import validate_paged
import record_dictionary_research as base
import layered_record_dictionary_benchmark as previous
import binary_symbol_entropy_research as entropy

CASES=("binary-skewed","binary-uniform","binary-extreme","binary-alternating")
def fixture(path,n,kind):
    if kind in previous.CASES:return previous.fixture(path,n,kind)
    h=hashlib.sha256()
    with path.open("wb") as out:
        out.write(b'{"song":{"notes":[{"sectionNotes":[')
        for i in range(n):
            bit=(i==n-1) if kind=="binary-extreme" else i%2
            note=b"[1,1,0]" if bit else b"[0,1,0]"
            if i:out.write(b",")
            out.write(note);h.update(ghx.RECORD.pack(0,len(note)));h.update(note)
        out.write(b"]}]}}")
    return h.hexdigest()

def run(native,n,cases,targets):
    with tempfile.TemporaryDirectory(prefix="ghx-symbol-entropy-") as tmp:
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
                # Report actual entropy body and stream cost, before generic
                # byte compression. For ineligible singleton/multi-key blocks
                # report no whole-chart entropy rate instead of ignoring them.
                metrics=dict(eligible_notes=0,entropy_body_bytes=0,entropy_stream_bytes=0,
                             entropy_frame_bytes=0,all_notes=0)
                with paged.PagedReader(dst) as reader:
                    ordered=hashlib.sha256()
                    for i in range(reader.block_count):
                        codec,count,size,digest,payload=reader.block_payload(i)
                        raw=reader.decode_payload(codec,payload,size)
                        if ghx.digest(raw)!=digest:raise ValueError("metric block digest")
                        ordered.update(raw);metrics["all_notes"]+=count
                        options=[(w,m) for w,m in entropy.candidates(raw) if m["outer_codec"]==0]
                        if options:
                            wire,m=min(options,key=lambda pair:len(pair[0]))
                            if m["rows"]!=count:raise ValueError("metric count")
                            metrics["eligible_notes"]+=count
                            metrics["entropy_body_bytes"]+=m["entropy_body_bytes"]
                            metrics["entropy_stream_bytes"]+=m["entropy_stream_bytes"]
                            metrics["entropy_frame_bytes"]+=len(wire)
                    if ordered.hexdigest()!=expected or metrics["all_notes"]!=n:
                        raise ValueError("metric source identity")
                for path in (dst,group):
                    report=validate_paged.validate(path,n)
                    if report["record_sha256"]!=expected or report["actual_notes"]!=n:
                        raise ValueError("baseline identity")
                    result=base.evaluate(path,n,candidate_fn=entropy.candidates,tag=entropy.TAG)
                    if result["record_sha256"]!=expected or result["notes"]!=n:
                        raise ValueError("entropy identity")
                    reports.append(result)
                baseline=min(r["source_bytes"] for r in reports)
                best=min(r["best_bytes"] for r in reports)
                for k in ("body","stream","frame"):
                    metrics["entropy_"+k+"_bits_per_note"]=(
                        8*metrics["entropy_"+k+"_bytes"]/n if metrics["eligible_notes"]==n else None)
                row=dict(target=target,absolute_bytes=baseline,best_bytes=best,
                    absolute_bits_per_note=8*baseline/n,best_bits_per_note=8*best/n,
                    pack_seconds=packed-start,research_seconds=perf_counter()-packed,
                    representation_metrics=metrics,reports=reports)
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
    if not 2<=a.notes<=100000 or len(a.targets)>4 or any(not 1<=v<=ghx.MAX_BLOCK for v in a.targets):
        p.error("bounded research limits")
    run(a.native.resolve(),a.notes,a.cases,a.targets)
if __name__=="__main__":main()
