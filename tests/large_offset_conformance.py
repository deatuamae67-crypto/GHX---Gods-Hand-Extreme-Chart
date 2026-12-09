"""Sparse seek/overflow regression. Sparse fixtures are intentionally NOT valid full archives.

A hole separates two explicit records. Selective reads of the second record
must work, but full validation must reject the impossible first block extent.
No holes or implicit note generators are accepted by the format.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import ghx
import ghx_paged as paged
import ghx_hierarchy as hierarchy
import validate_ghx
import validate_paged

U64=(1<<64)-1
OFFSETS=((1<<31)+17,(1<<32)+19,(64<<30)+23)
NOTE=b'[123456789,2,7,"large-offset"]'
RAW=ghx.RECORD.pack(0,len(NOTE))+NOTE

def create_sparse(path,offset,revision):
    chart={"song":{"notes":[{"sectionNotes":[]}]}}
    compact=revision>=4
    with path.open("wb") as out:
        out.write(ghx.HEADER.pack(b"GHX1",revision))
        paged.write_block(out,0,1,len(RAW),ghx.digest(RAW),RAW,compact)
        out.seek(offset)
        paged.write_block(out,0,1,len(RAW),ghx.digest(RAW),RAW,compact)
        if revision<3:
            root={"chart":chart,"notes":2,"blocks":[8,offset]}
            if revision==2:root["temporal"]=[["123456789","123456789","123456796"]]*2
            ghx.write_manifest(out,ghx.encode_json(root).encode(),True)
        else:
            with tempfile.TemporaryFile() as pages,tempfile.TemporaryFile() as entries:
                spool=paged.PageSpool(pages,entries,1,True,compact)
                for pos in (8,offset):spool.append(pos,["123456789","123456789","123456796"])
                spool.finish(out,chart,2,group_width=16 if revision==8 else 0)

def reject(fn):
    try:fn()
    except (ValueError,EOFError,OverflowError,OSError):return
    raise AssertionError("invalid input accepted")

def native_run(binary,*args,ok=True):
    p=subprocess.run([str(binary),*map(str,args)],capture_output=True,timeout=60)
    if (p.returncode==0)!=ok:raise AssertionError((args,p.returncode,p.stderr.decode(errors="replace")))
    return p.stdout

def test(root,binary=None):
    if os.name!="posix":raise RuntimeError("sparse allocation test requires POSIX filesystem")
    path=root/"sparse.ghx";cases=0
    for offset in OFFSETS:
        for revision in (1,2,3,4,8):
            create_sparse(path,offset,revision)
            stat=path.stat()
            # Prevent treating a dense 64 GiB allocation as a sparse test.
            assert stat.st_size>offset and stat.st_blocks*512<2**20
            cls=paged.PagedReader if revision>=3 else ghx.Reader
            validate=validate_paged.validate if revision>=3 else validate_ghx.validate
            with cls(path) as reader:
                assert reader.offsets[1]==offset
                codec,count,size,digest,payload=reader.block_payload(1)
                assert (codec,count,size,digest,payload)==(0,1,len(RAW),ghx.digest(RAW),RAW)
                assert list(reader.block_records(1))==[(0,ghx.decode_json(NOTE))]
                reject(lambda:next(reader.records(U64)))
            reject(lambda:validate(path,U64))
            if binary:
                assert json.loads(native_run(binary,"inspect",path))["declared_notes"]==2
                assert native_run(binary,"block",path,1,"--max-notes",U64)==RAW
                native_run(binary,"validate",path,"--max-notes",U64,ok=False)
            print(json.dumps({"revision":revision,"offset":offset,"logical_bytes":stat.st_size,
                "allocated_bytes":stat.st_blocks*512,"selective_record_sha256":hashlib.sha256(RAW).hexdigest(),
                "selective_read":True,"invalid_full_archive_rejected":True,"sparse":True}),flush=True)
            path.unlink();cases+=1
    # Positive budget boundaries are tested on a valid small archive, not
    # inferred from sparse invalid data. No 2^32-note count is fabricated.
    source=root/"source.json";source.write_text('{"song":{"notes":[{"sectionNotes":[[1,0,0],[1,0,0]]}]}}')
    flat=root/"flat.ghx";base=root/"base.ghx"
    ghx.pack(source,flat,"fast");paged.pack(source,base,"fast",compact_blocks=True)
    for path,cls,validate in ((flat,ghx.Reader,validate_ghx.validate),(base,paged.PagedReader,validate_paged.validate)):
        for limit in ((1<<32)-1,1<<32,(1<<32)+1,U64):
            assert validate(path,limit)["actual_notes"]==2
            with cls(path) as r:assert sum(1 for _ in r.records(limit))==2
            if binary:assert json.loads(native_run(binary,"validate",path,"--max-notes",limit))["actual_notes"]==2
        for limit in (-1,True,1<<64,1<<128):
            reject(lambda:validate(path,limit))
            with cls(path) as r:reject(lambda:list(r.records(limit)))
        if binary:native_run(binary,"validate",path,"--max-notes",1<<64,ok=False)
    for n in (-1,base.stat().st_size+1):
        reject(lambda:hierarchy.fingerprint(base,n))
    print(json.dumps({"sparse_cases":cases,"uint64_budget_boundaries":True,
        "valid_dense_large_archive_tested":False,"verified":True}),flush=True)

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("--native",type=Path)
    parser.add_argument("--workdir",type=Path);args=parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="ghx-offset-",dir=args.workdir) as tmp:
        test(Path(tmp),args.native.resolve() if args.native else None)
if __name__=="__main__":main()
