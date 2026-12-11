"""Benchmark actual GHX plus research ordinal index, including all sidecar bytes."""
import argparse
import hashlib
import json
from pathlib import Path
import random
import tempfile
from time import perf_counter
import ghx
import ghx_paged as paged
import ghx_grouped as grouped
import ordinal_index_research as ordinal

CASES=("identical","variable")
def fixture(path,n,kind):
    rows=[];h=hashlib.sha256();rng=random.Random(921)
    with path.open("wb") as out:
        out.write(b'{"song":{"notes":[{"sectionNotes":[')
        for i in range(n):
            note=b"[0,1,0]" if kind=="identical" else b'[%d,%d,%d,"%s"]'%(i*3,i%4,i%9,b"x"*rng.randrange(1,65))
            if i:out.write(b",")
            out.write(note);h.update(ghx.RECORD.pack(0,len(note)));h.update(note)
            rows.append(note)
        out.write(b"]}]}}")
    return rows,h.hexdigest()

def run(n,targets,queries,cases):
    with tempfile.TemporaryDirectory(prefix="ghx-ordinal-") as tmp:
        root=Path(tmp);src=root/"src.json";idx=root/"ordinal.ghoi"
        for kind in cases:
            notes,digest=fixture(src,n,kind)
            rng=random.Random(127);ordinals=[0,n-1]+[rng.randrange(n) for _ in range(queries-2)]
            for target in targets:
                base=root/"base.ghx";group=root/"group.ghx"
                paged.pack(src,base,"fast",target,16,False,n,False,True)
                grouped.reframe(base,group,(64,),n,True)
                for archive in (base,group):
                    archive_bytes=archive.stat().st_size
                    for stride in ordinal.STRIDES:
                        start=perf_counter();report=ordinal.build(archive,idx,stride,n);build_seconds=perf_counter()-start
                        if report["record_sha256"]!=digest or report["index_bytes"]!=idx.stat().st_size:
                            raise ValueError("index/source identity")
                        start=perf_counter()
                        with ordinal.View(archive,idx,n) as v:
                            open_seconds=perf_counter()-start
                            start=perf_counter();steps=[]
                            for i in ordinals:steps.append(v.locate(i)[3])
                            locate_seconds=perf_counter()-start
                            # Distinguish archive positioning from full record retrieval.
                            v.cached=None;start=perf_counter()
                            for i in ordinals:
                                if v.record_at(i)!=(0,notes[i]):raise ValueError("ordinal record mismatch")
                            lookup_seconds=perf_counter()-start
                            # Repeated access to a verified decoded block.
                            v.record_at(n//2);start=perf_counter()
                            for _ in ordinals:
                                if v.record_at(n//2)!=(0,notes[n//2]):raise ValueError("cached record mismatch")
                            cached_seconds=perf_counter()-start
                            print(json.dumps(dict(fixture=kind,notes=n,target=target,revision=v.reader.revision,
                                blocks=v.blocks,stride=stride,archive_bytes=archive_bytes,
                                sidecar_bytes=report["index_bytes"],combined_bytes=archive_bytes+report["index_bytes"],
                                combined_bits_per_note=8*(archive_bytes+report["index_bytes"])/n,
                                index_bits_per_note=8*report["index_bytes"]/n,build_seconds=build_seconds,
                                verified_open_seconds=open_seconds,queries=len(ordinals),record_sha256=digest,
                                mean_headers=sum(steps)/len(steps),max_headers=max(steps),header_bound=stride,
                                mean_locate_us=locate_seconds*1e6/len(steps),
                                mean_record_lookup_us=lookup_seconds*1e6/len(steps),
                                mean_cached_lookup_us=cached_seconds*1e6/len(steps),verified=True),
                                sort_keys=True),flush=True)
                        idx.unlink()
                base.unlink();group.unlink()

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--notes",type=int,default=20000)
    p.add_argument("--targets",type=int,nargs="+",default=[1024,65536])
    p.add_argument("--queries",type=int,default=200);p.add_argument("--cases",nargs="+",choices=CASES,default=CASES);a=p.parse_args()
    if not 2<=a.notes<=100000 or not 2<=a.queries<=10000 or len(a.targets)>4 or any(not 1<=t<=ghx.MAX_BLOCK for t in a.targets):
        p.error("bounded research limits")
    run(a.notes,a.targets,a.queries,a.cases)
if __name__=="__main__":main()
