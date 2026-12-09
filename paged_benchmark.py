"""Measure directory overhead and cache behavior on explicit synthetic records."""
import argparse
import json
from pathlib import Path
import random
import tempfile
from time import perf_counter
import ghx
import ghx_paged
import validate_paged

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--notes",type=int,default=20000)
    args=p.parse_args()
    if not 1<=args.notes<=100000:p.error("bounded benchmark: 1..100000 notes")
    rng=random.Random(921)
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);src=root/"source.json";plain=root/"plain.ghx"
        with src.open("w",encoding="utf-8") as f:
            f.write('{"song":{"notes":[{"sectionNotes":[')
            for i in range(args.notes):
                if i:f.write(",")
                f.write(f"[{i*3+rng.randrange(3)},{rng.randrange(8)},{rng.randrange(100)}]")
            f.write("]}]}}")
        ghx.pack(src,plain,"fast",block_size=256,indexed=True,compressed_manifest=True)
        with ghx.Reader(plain) as r:
            block_bytes=r.end-8
            print(json.dumps({"format":"revision 2 compressed manifest","notes":args.notes,
                              "blocks":len(r.offsets),"bytes":plain.stat().st_size,
                              "auxiliary_bytes":plain.stat().st_size-block_bytes-8}),flush=True)
        for page_rows in (64,256,1024):
            path=root/f"{page_rows}.ghx"
            ghx_paged.convert(plain,path,page_rows)
            start=perf_counter()
            with ghx_paged.PagedReader(path,cache_pages=2) as r:
                opening=perf_counter()-start
                assert not r.cache
                for i in (0,len(r.offsets)//2,len(r.offsets)-1):
                    assert list(r.block_records(i))
                assert len(r.cache)<=2
                assert validate_paged.validate(path)["actual_notes"]==args.notes
                print(json.dumps({"format":"revision 3 experimental","notes":args.notes,
                    "page_rows":page_rows,"pages":r.page_count,"blocks":len(r.offsets),
                    "bytes":path.stat().st_size,"auxiliary_bytes":path.stat().st_size-block_bytes-8,
                    "open_seconds":opening,"cached_pages":len(r.cache),"verified":True}),flush=True)
if __name__=="__main__":main()
