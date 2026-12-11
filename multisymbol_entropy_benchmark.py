"""Measure multialphabet direct rANS against actual native Absolute."""
import argparse
import hashlib
import json
from pathlib import Path
import random
import subprocess
import tempfile
from time import perf_counter
import ghx
import ghx_paged as paged
import ghx_grouped as grouped
import validate_paged
import record_dictionary_research as base
import multisymbol_entropy_research as entropy

CASES=("ternary-skewed","vocabulary-64","context-64","uniform-256")
def fixture(path,n,kind):
    rng=random.Random(921);digest=hashlib.sha256();prev=0
    with path.open("wb") as out:
        out.write(b'{"song":{"notes":[{"sectionNotes":[')
        for i in range(n):
            if kind=="ternary-skewed":
                s=i if i<3 else (rng.randrange(1,3) if rng.randrange(100)==0 else 0)
            elif kind=="vocabulary-64":
                s=i if i<64 else rng.randrange(64)
            elif kind=="context-64":
                s=i if i<64 else ((prev%4+1)%4)+4*rng.randrange(16)
            else:s=i if i<256 else rng.randrange(256)
            prev=s;note=("[%d,1,0]"%s).encode("ascii")
            if i:out.write(b",")
            out.write(note);digest.update(ghx.RECORD.pack(0,len(note)));digest.update(note)
        out.write(b"]}]}}")
    return digest.hexdigest()

def run(native,n,cases,targets):
    with tempfile.TemporaryDirectory(prefix="ghx-multisymbol-") as tmp:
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
                covered=body=stream=rows=0;ordered=hashlib.sha256()
                with paged.PagedReader(dst) as reader:
                    for i in range(reader.block_count):
                        codec,count,size,digest,payload=reader.block_payload(i)
                        raw=reader.decode_payload(codec,payload,size)
                        if ghx.digest(raw)!=digest:raise ValueError("metric digest")
                        rows+=count;ordered.update(raw)
                        options=[(w,m) for w,m in entropy.candidates(raw) if m["outer_codec"]==0]
                        if options:
                            _,m=min(options,key=lambda pair:len(pair[0]))
                            if m["rows"]!=count:raise ValueError("metric count")
                            covered+=count;body+=m["entropy_body_bytes"];stream+=m["entropy_stream_bytes"]
                if rows!=n or ordered.hexdigest()!=expected:raise ValueError("metric source identity")
                for path in (dst,group):
                    report=validate_paged.validate(path,n)
                    result=base.evaluate(path,n,candidate_fn=entropy.candidates,tag=entropy.TAG)
                    if any(r["record_sha256"]!=expected for r in (report,result)) or report["actual_notes"]!=n or result["notes"]!=n:
                        raise ValueError("archive source identity")
                    reports.append(result)
                baseline=min(r["source_bytes"] for r in reports);best=min(r["best_bytes"] for r in reports)
                row=dict(target=target,absolute_bytes=baseline,best_bytes=best,
                    absolute_bits_per_note=8*baseline/n,best_bits_per_note=8*best/n,
                    eligible_notes=covered,entropy_body_bytes=body,entropy_stream_bytes=stream,
                    entropy_body_bits_per_note=8*body/n if covered==n else None,
                    entropy_stream_bits_per_note=8*stream/n if covered==n else None,
                    pack_seconds=packed-start,research_seconds=perf_counter()-packed,reports=reports)
                results.append(row);print(json.dumps(dict(fixture=kind,notes=n,**row),sort_keys=True),flush=True)
                dst.unlink();group.unlink()
            baseline=min(r["absolute_bytes"] for r in results);best=min(r["best_bytes"] for r in results)
            print(json.dumps(dict(fixture=kind,notes=n,record_sha256=expected,verified=True,
                best_absolute_bytes=baseline,best_hypothetical_bytes=best,
                absolute_bits_per_note=8*baseline/n,best_bits_per_note=8*best/n),sort_keys=True),flush=True)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--native",type=Path,required=True);p.add_argument("--notes",type=int,default=20000)
    p.add_argument("--cases",nargs="+",choices=CASES,default=CASES)
    p.add_argument("--targets",nargs="+",type=int,default=[8388608]);a=p.parse_args()
    if not 256<=a.notes<=100000 or len(a.targets)>4 or any(not 1<=t<=ghx.MAX_BLOCK for t in a.targets):
        p.error("bounded research limits")
    run(a.native.resolve(),a.notes,a.cases,a.targets)
if __name__=="__main__":main()
