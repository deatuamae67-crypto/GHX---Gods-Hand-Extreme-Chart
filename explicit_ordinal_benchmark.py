"""Complete physical archive accounting, exact global ordinal parity."""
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
import explicit_ordinal_research as e
import adaptive_explicit_pages_research as adaptive
import explicit_compression_cache as compression_cache
import integrated_entropy_ordinal_research as integrated

def run(n,kind,native=None,version=3,local_stride=65536,max_page_bytes=adaptive.MAX_PAGE_BYTES,cache_bytes=compression_cache.DEFAULT_BYTES,compression_search='standard',index_search='standard'):
    rng=random.Random(921)
    def notes():
        for i in range(n):
            if kind=="identical":k=0
            elif kind=="alternating":k=i%2
            elif kind=="rare":k=int(rng.randrange(1000)==0)
            else:k=i
            yield b"[%d,1,0]"%k
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);src=root/"chart.json";base=root/"base.ghx";dest=root/"explicit.ghxo"
        ordinals=[0,n-1]+[i for i in (255,256,4095,4096,65535,65536) if i<n]+[random.Random(921+i).randrange(n) for i in range(200)]
        wanted=set(ordinals);expected={};sha=hashlib.sha256()
        with src.open("wb") as out:
            out.write(b'{"song":{"notes":[{"sectionNotes":[')
            for i,note in enumerate(notes()):
                if i:out.write(b",")
                out.write(note);sha.update(ghx.RECORD.pack(0,len(note)));sha.update(note)
                if i in wanted:expected[i]=note
            out.write(b']}]}}')
        start=perf_counter()
        paged.pack(src,base,"fast",8388608,16,False,n,False,True)
        pack_seconds=perf_counter()-start;start=perf_counter()
        report=e.build(base,dest,4096,local_stride,n,version=version,max_page_bytes=max_page_bytes,cache_bytes=cache_bytes,compression_search=compression_search,index_search=index_search)
        assert report['max_raw_page_bytes']<=max_page_bytes
        build_seconds=perf_counter()-start
        assert report["notes"]==report["explicit_ids"]==n
        assert report["record_sha256"]==sha.hexdigest() and report["total_bytes"]==dest.stat().st_size
        with e.View(dest,n) as v:
            for i in ordinals:assert v.record_at(i)==(0,expected[i])
        if native is not None:
            query=(" ".join(map(str,ordinals))+"\n").encode()
            output=b"".join(ghx.RECORD.pack(0,len(expected[i]))+expected[i] for i in ordinals)
            def call(path,budget,ok=True,q=query):
                p=subprocess.run([str(native),str(path),str(budget)],input=q,capture_output=True,timeout=180)
                if p.returncode!=(0 if ok else 1):raise ValueError((p.returncode,p.stderr[:1000]))
                if ok:assert p.stdout==output
            call(dest,n);call(dest,n-1,False);call(dest,n,False,str(n).encode())
            bad=root/"bad.ghxo";wire=dest.read_bytes();a,index=integrated.extent(dest)
            for data in (wire[:-1],wire+b'x',wire[:-integrated.TRAILER.size]+integrated.TRAILER.pack(b"GHXO",2,a,index)):
                bad.write_bytes(data);call(bad,n,False)
            if version==4 and report['tag_counts'].get(55,0):
                bad.write_bytes(wire[:-integrated.TRAILER.size]+integrated.TRAILER.pack(b'GHXO',3,a,index))
                call(bad,n,False)
            if version==5 and report['tag_counts'].get(56,0):
                for older in (3,4):
                    bad.write_bytes(wire[:-integrated.TRAILER.size]+integrated.TRAILER.pack(b'GHXO',older,a,index))
                    call(bad,n,False)
            if version==6:
                for older in (3,4,5):
                    bad.write_bytes(wire[:-integrated.TRAILER.size]+integrated.TRAILER.pack(b'GHXO',older,a,index))
                    call(bad,n,False)
        print(json.dumps(dict(fixture=kind,json_bytes=src.stat().st_size,
              framing_bytes=report["total_bytes"]-report["payload_bytes"],
              pack_seconds=pack_seconds,build_seconds=build_seconds,
              queries=len(ordinals),native_verified=native is not None,**report)),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--notes",type=int,default=100000)
    p.add_argument("--kind",choices=("identical","alternating","rare","unique"),default="alternating")
    p.add_argument("--native",type=Path)
    p.add_argument("--version",type=int,choices=(3,4,5,6),default=3)
    p.add_argument("--local-stride",choices=("auto",*map(str,adaptive.STRIDES)),default="65536")
    p.add_argument("--max-page-bytes",type=int,default=adaptive.MAX_PAGE_BYTES)
    p.add_argument("--cache-bytes",type=int,default=compression_cache.DEFAULT_BYTES)
    p.add_argument("--compression-search",choices=("standard","tuned"),default="standard")
    p.add_argument('--index-search',choices=('standard','tuned'),default='standard')
    a=p.parse_args()
    if not 2<=a.notes<=1000000:p.error("bounded benchmark")
    if a.kind=="unique" and a.notes>10000:p.error("unique benchmark budget")
    run(a.notes,a.kind,a.native.resolve() if a.native else None,a.version,
        None if a.local_stride=='auto' else int(a.local_stride),a.max_page_bytes,a.cache_bytes,a.compression_search,a.index_search)
