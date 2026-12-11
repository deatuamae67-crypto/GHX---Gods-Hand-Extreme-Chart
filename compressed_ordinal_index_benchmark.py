"""Benchmark physical GHX + GHO1/GHO2 at matched ordinal stride."""
import argparse
import json
from pathlib import Path
import random
import tempfile
from time import perf_counter
import ghx
import ghx_paged as paged
import ghx_grouped as grouped
import ordinal_index_research as old
import compressed_ordinal_index_research as compact
import ordinal_index_benchmark as fixtures

def run(n,targets,queries,cases):
    with tempfile.TemporaryDirectory(prefix="ghx-ordinal-compressed-") as tmp:
        root=Path(tmp);src=root/"src.json";idx=root/"idx.ghoi";prior=root/"old.ghoi"
        for kind in cases:
            notes,digest=fixtures.fixture(src,n,kind)
            rng=random.Random(127)
            ordinals=[0,n-1]+[rng.randrange(n) for _ in range(queries-2)]
            for target in targets:
                base=root/"base.ghx";group=root/"group.ghx"
                paged.pack(src,base,"fast",target,16,False,n,False,True)
                grouped.reframe(base,group,(64,),n,True)
                for archive in (base,group):
                    archive_bytes=archive.stat().st_size
                    for stride in old.STRIDES:
                        start=perf_counter();a=old.build(archive,prior,stride,n);old_build=perf_counter()-start
                        start=perf_counter();b=compact.build(archive,idx,stride,n);new_build=perf_counter()-start
                        if a["record_sha256"]!=digest or b["record_sha256"]!=digest:
                            raise ValueError("source digest mismatch")
                        if a["index_bytes"]!=prior.stat().st_size or b["index_bytes"]!=idx.stat().st_size:
                            raise ValueError("physical index size mismatch")
                        if a["index_bytes"]!=b["old_index_bytes"]:raise ValueError("baseline size mismatch")
                        start=perf_counter()
                        with old.View(archive,prior,n) as x:
                            old_open=perf_counter()-start;start=perf_counter()
                            with compact.View(archive,idx,n) as y:
                                new_open=perf_counter()-start
                                def measure(view):
                                    start=perf_counter();steps=[]
                                    for i in ordinals:steps.append(view.locate(i)[3])
                                    locate=perf_counter()-start;view.cached=None
                                    start=perf_counter()
                                    for i in ordinals:
                                        if view.record_at(i)!=(0,notes[i]):raise ValueError("ordinal mismatch")
                                    return steps,locate,perf_counter()-start
                                sa,la,ra=measure(x);sb,lb,rb=measure(y)
                                if sa!=sb or max(sb)>stride:raise ValueError("locator bound mismatch")
                                best=min(a["index_bytes"],b["index_bytes"])
                                print(json.dumps(dict(fixture=kind,notes=n,target=target,
                                    revision=y.reader.revision,stride=stride,blocks=y.blocks,
                                    archive_bytes=archive_bytes,gho1_bytes=a["index_bytes"],
                                    gho2_bytes=b["index_bytes"],best_index_bytes=best,
                                    selected="GHO2" if b["index_bytes"]<a["index_bytes"] else "GHO1",
                                    saved_bytes=a["index_bytes"]-best,
                                    combined_bytes=archive_bytes+best,
                                    combined_bits_per_note=8*(archive_bytes+best)/n,
                                    page_modes=b["page_modes"],pages=y.pages,queries=queries,
                                    old_build_seconds=old_build,new_build_seconds=new_build,
                                    old_verified_open_seconds=old_open,new_verified_open_seconds=new_open,
                                    old_locate_us=la*1e6/queries,new_locate_us=lb*1e6/queries,
                                    old_record_us=ra*1e6/queries,new_record_us=rb*1e6/queries,
                                    max_headers=max(sb),header_bound=stride,
                                    record_sha256=digest,verified=True),sort_keys=True),flush=True)
                        prior.unlink();idx.unlink()
                base.unlink();group.unlink()

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--notes",type=int,default=20000)
    p.add_argument("--targets",type=int,nargs="+",default=[1024,65536])
    p.add_argument("--queries",type=int,default=200);p.add_argument("--cases",nargs="+",choices=fixtures.CASES,default=fixtures.CASES);a=p.parse_args()
    if not 2<=a.notes<=100000 or not 2<=a.queries<=10000 or len(a.targets)>4 or any(not 1<=t<=ghx.MAX_BLOCK for t in a.targets):
        p.error("bounded research limits")
    run(a.notes,a.targets,a.queries,a.cases)
if __name__=="__main__":main()
