"""Measure physical GHXO bytes and in-place ordinal query costs."""
import argparse
import json
from pathlib import Path
import random
import tempfile
from time import perf_counter
import ghx
import ghx_paged as paged
import embedded_ordinal_index_research as embedded
import ordinal_index_benchmark as fixtures

def run(n,queries):
    with tempfile.TemporaryDirectory(prefix="ghx-embedded-ordinal-") as tmp:
        root=Path(tmp);src=root/"src.json";base=root/"base.ghx";dest=root/"embedded.ghx"
        for kind in fixtures.CASES:
            notes,digest=fixtures.fixture(src,n,kind)
            paged.pack(src,base,"fast",65536,16,False,n,False,True)
            rng=random.Random(921);ordinals=[0,n-1]+[rng.randrange(n) for _ in range(queries-2)]
            for stride in (256,1024,4096):
                start=perf_counter();report=embedded.embed(base,dest,stride,n);build=perf_counter()-start
                if report["record_sha256"]!=digest or report["embedded_bytes"]!=dest.stat().st_size:
                    raise ValueError("embedded identity")
                start=perf_counter()
                with embedded.View(dest,n) as view:
                    opened=perf_counter()-start
                    start=perf_counter()
                    for i in ordinals:
                        if view.record_at(i)!=(0,notes[i]):raise ValueError("ordinal mismatch")
                    lookup=perf_counter()-start
                    print(json.dumps(dict(fixture=kind,notes=n,stride=stride,
                        archive_bytes=base.stat().st_size,index_bytes=report["index_bytes"],
                        trailer_bytes=report["trailer_bytes"],embedded_bytes=dest.stat().st_size,
                        bits_per_note=8*dest.stat().st_size/n,queries=queries,
                        build_seconds=build,verified_open_seconds=opened,
                        mean_lookup_us=lookup*1e6/queries,record_sha256=digest,verified=True)),flush=True)
                dest.unlink()
            base.unlink()

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--notes",type=int,default=20000)
    p.add_argument("--queries",type=int,default=200);a=p.parse_args()
    if not 2<=a.notes<=100000 or not 2<=a.queries<=10000:p.error("bounded research limits")
    run(a.notes,a.queries)
if __name__=="__main__":main()
