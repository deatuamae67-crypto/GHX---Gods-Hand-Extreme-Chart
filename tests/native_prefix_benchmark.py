"""Report real wall-clock times; no timing threshold or speedup assertion."""
import hashlib
import json
from pathlib import Path
import random
import sys
import tempfile
import time
import ghx
import ghx_prefix_resume as resume
import ghx_stage
import ghx_stage_index

def timed(fn,*args,**kwargs):
    start=time.perf_counter();value=fn(*args,**kwargs)
    return value,time.perf_counter()-start

def run(binary,n=16000):
    with tempfile.TemporaryDirectory(prefix="ghx-prefix-benchmark-") as tmp:
        root=Path(tmp);src=root/"src";stage=root/"stage";index=root/"index";rng=random.Random(855)
        with src.open("wb") as out:
            out.write(b'{"song":{"notes":[{"sectionNotes":[')
            for i in range(n):
                note=[i*7,i%4,0,"repeat" if i%3 else rng.randbytes(64).hex()]
                if i:out.write(b",")
                out.write(ghx.encode_json(note).encode())
            out.write(b']}]}}')
        built,stage_seconds=timed(ghx_stage.build,src,stage,n)
        ix,index_seconds=timed(ghx_stage_index.build,src,stage,index,65536,n)
        print(json.dumps(dict(notes=n,stage_bytes=stage.stat().st_size,chunks=ix["chunks"],
                              stage_seconds=stage_seconds,index_seconds=index_seconds)),flush=True)
        reference={}
        for transport,workers in (("files",1),("pipe",1),("files",4),("pipe",4)):
            key=f"{transport}-{workers}";dest=root/(key+".ghx");work=root/key
            args=(src,stage,index,dest,work,"fast",16384,16,True,True,1,64,n)
            opts=dict(adaptive=True,persist_pages=True,native_encoder=binary,workers=workers,native_transport=transport)
            first,first_seconds=timed(resume.pack,*args,**opts,stop_after_chunks=max(1,ix["chunks"]//2))
            assert first["paused"]
            final,resume_seconds=timed(resume.pack,*args,**opts)
            assert final["record_sha256"]==built["record_sha256"]
            digest=hashlib.sha256(dest.read_bytes()).hexdigest()
            reference[key]=digest
            dest.unlink()
            replay,final_seconds=timed(resume.pack,*args,**opts)
            assert replay["new_chunks"]==0 and hashlib.sha256(dest.read_bytes()).hexdigest()==digest
            print(json.dumps(dict(transport=transport,workers=workers,notes=n,bytes=dest.stat().st_size,
                                  first_half_seconds=first_seconds,resume_seconds=resume_seconds,
                                  completed_replay_seconds=final_seconds,total_interrupted_seconds=first_seconds+resume_seconds,
                                  archive_sha256=digest,record_sha256=final["record_sha256"])),flush=True)
        assert len(set(reference.values()))==1
if __name__=="__main__":run(Path(sys.argv[1]).resolve(),int(sys.argv[2]) if len(sys.argv)>2 else 16000)
