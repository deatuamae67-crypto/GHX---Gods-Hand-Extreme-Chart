"""Compare partial dictionaries against ordinary Absolute across block targets."""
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
import shared_record_dictionary_benchmark as previous
import shared_record_dictionary_research as base
import partial_record_dictionary as partial
import validate_paged

CASES=("identical","repeated-vocabulary","outliers-1","outliers-10")

def fixture(path,n,kind):
    if not kind.startswith("outliers-"):return previous.fixture(path,n,kind)
    ratio=int(kind.split("-")[1]);rng=random.Random(921);h=hashlib.sha256()
    vocabulary=[('[%d,%d,0,"%s"]'%(i*7,i%4,hashlib.sha256(str(i).encode()).hexdigest())).encode() for i in range(64)]
    with path.open("wb") as out:
        out.write(b'{"song":{"notes":[{"sectionNotes":[')
        for i in range(n):
            note=('[%d,3,0,"%s"]'%(i+1000000,hashlib.sha256(("outlier"+str(i)).encode()).hexdigest())).encode() if i%100<ratio else vocabulary[rng.randrange(64)]
            if i:out.write(b",")
            out.write(note);h.update(ghx.RECORD.pack(0,len(note)));h.update(note)
        out.write(b"]}]}}")
    return h.hexdigest()

def run(binary,n,cases,targets,bank_sizes=base.BANK_SIZES):
    with tempfile.TemporaryDirectory(prefix="ghx-partial-dict-") as tmp:
        root=Path(tmp);src=root/"src"
        for kind in cases:
            expected=fixture(src,n,kind);results=[]
            for target in targets:
                ordinary=root/"absolute.ghx";group=root/"group.ghx";start=perf_counter()
                subprocess.run([str(binary),"pack",str(src),str(ordinary),"--profile","absolute","--block-size",str(target),
                    "--page-rows","16","--compact-blocks","--max-notes",str(n),"--workers","4"],check=True,capture_output=True,timeout=1800)
                if validate_paged.validate(ordinary,n)["record_sha256"]!=expected:raise ValueError("baseline digest")
                grouped.reframe(ordinary,group,(64,),n,True)
                a,b=(base.evaluate(path,n,variants=((37,base.encode_block),(38,partial.encode_block)),bank_sizes=bank_sizes,mixed=True) for path in (ordinary,group))
                if a["record_sha256"]!=expected or b["record_sha256"]!=expected:raise ValueError("research digest")
                baseline=min(a["source_bytes"],b["source_bytes"])
                sizes={tag:min([baseline]+[x["archive_bytes"] for r in (a,b) for x in r["candidates"]
                    if x["tag"]==tag and x["stats"].get("replaced_blocks")]) for tag in (37,38,"mixed")}
                row=dict(target=target,absolute=baseline,full=sizes[37],partial=sizes[38],mixed=sizes["mixed"],seconds=perf_counter()-start,
                         bank_sizes=list(bank_sizes))
                # Record candidate details, including the actual trained bank size.
                row["candidates"]=[dict(layout=layout,**x) for layout,r in (("ordinary",a),("grouped",b)) for x in r["candidates"]]
                results.append(row);print(json.dumps(dict(fixture=kind,notes=n,**row),sort_keys=True),flush=True)
                ordinary.unlink();group.unlink()
            best={key:min(x[key] for x in results) for key in ("absolute","full","partial","mixed")}
            print(json.dumps(dict(fixture=kind,notes=n,best_across_targets=best,verified=True,
                best_hypothetical_bytes=min(best.values()),record_sha256=expected),sort_keys=True),flush=True)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--native",required=True,type=Path)
    p.add_argument("--notes",type=int,default=20000);p.add_argument("--cases",nargs="+",choices=CASES,default=CASES)
    p.add_argument("--targets",nargs="+",type=int,default=[65536,262144,8388608]);p.add_argument("--width-search",action="store_true",help="test bank sizes below ID width boundaries");a=p.parse_args()
    if not 1<=a.notes<=100000 or any(not 1<=v<=ghx.MAX_BLOCK for v in a.targets):p.error("bounded research limits")
    run(a.native.resolve(),a.notes,a.cases,a.targets,base.WIDTH_BANK_SIZES if a.width_search else base.BANK_SIZES)
if __name__=="__main__":main()
