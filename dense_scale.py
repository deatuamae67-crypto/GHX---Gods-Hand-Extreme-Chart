"""Opt-in real dense large-file test, one explicitly encoded record per note.

Uses stored blocks, not compression; isolates physical addressing, counting,
streaming integrity and filesystem throughput. Never use as compression evidence.
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
from time import perf_counter
import ghx
import ghx_paged as paged
import validate_paged
from corpus_audit import native_check

def run(target_bytes,workdir,native=None):
    if not 1<=target_bytes<(1<<63):raise ValueError("invalid dense target")
    workdir=Path(workdir)
    # Eight individual ~512 KiB JSON records per physical block.
    # Distinct timestamps; duplicates across blocks are legitimate notes.
    suffix=b"x"*(512*1024-128)
    raw=b"".join(ghx.RECORD.pack(0,len(note))+note for note in
                 (b"["+str(i).encode()+b',0,0,"'+suffix+b'"]' for i in range(8)))
    checksum=ghx.digest(raw);expected=hashlib.sha256();count=0
    if shutil.disk_usage(workdir).free<target_bytes+(64<<20):
        raise OSError("insufficient free disk space for real dense test")
    with tempfile.TemporaryDirectory(prefix="ghx-dense-",dir=workdir) as tmp:
        path=Path(tmp)/"dense.ghx";start=perf_counter()
        chart={"song":{"notes":[{"sectionNotes":[]}]}}
        with path.open("wb") as out,tempfile.TemporaryFile(dir=tmp) as pages,tempfile.TemporaryFile(dir=tmp) as entries:
            spool=paged.PageSpool(pages,entries,64,True,True)
            out.write(ghx.HEADER.pack(b"GHX1",8))
            while out.tell()<target_bytes:
                spool.append(out.tell(),["0","7","7"])
                paged.write_block(out,0,8,len(raw),checksum,raw,True)
                expected.update(raw);count+=8
            spool.finish(out,chart,count,group_width=64)
        written=path.stat().st_size;write_seconds=perf_counter()-start
        start=perf_counter()
        report=validate_paged.validate(path,count)
        if report["actual_notes"]!=count or report["record_sha256"]!=expected.hexdigest():
            raise ValueError("dense archive digest mismatch")
        validation_seconds=perf_counter()-start
        with paged.PagedReader(path) as r:
            codec,rows,size,digest,data=r.block_payload(r.block_count-1)
            if (codec,rows,size,digest,data)!=(0,8,len(raw),checksum,raw):
                raise ValueError("last physical block mismatch")
            last=r.offsets[-1]
        result=dict(report,archive_bytes=written,last_block_offset=last,
                    write_seconds=write_seconds,validation_seconds=validation_seconds,
                    stored_blocks=True,synthetic=True,dense=True)
        if native:result["native_validation_seconds"]=native_check(native,path,count,expected.hexdigest(),count)
        print(json.dumps(result),flush=True)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--bytes",type=int,required=True,help="actual dense file target, not a sparse extent")
    p.add_argument("--workdir",type=Path,required=True)
    p.add_argument("--native",type=Path);a=p.parse_args()
    run(a.bytes,a.workdir,a.native.resolve() if a.native else None)
if __name__=="__main__":main()
