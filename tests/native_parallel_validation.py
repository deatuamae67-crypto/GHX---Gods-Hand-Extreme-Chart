"""Ordered native parallel validation versus independent Python digest."""
import hashlib
import json
from pathlib import Path
import random
import struct
import subprocess
import sys
import tempfile
from time import perf_counter
import ghx
import ghx_paged as paged
import ghx_grouped as grouped
import train_models
import validate_ghx
import validate_paged

def run(binary):
    def call(command,path,*args,ok=True):
        result=subprocess.run([str(binary),command,str(path),*map(str,args)],capture_output=True)
        if (result.returncode==0)!=ok:raise ValueError(f"{command}: unexpected result {result.stderr[:300]!r}")
        return result.stdout
    with tempfile.TemporaryDirectory(prefix="ghx-parallel-validation-") as tmp:
        root=Path(tmp);src=root/"chart.json";rng=random.Random(921);h=hashlib.sha256()
        n=6000
        with src.open("wb") as out:
            out.write(b'{"song":{"notes":[')
            for section in range(3):
                if section:out.write(b",")
                out.write(b'{"sectionNotes":[')
                for i in range(n//3):
                    note=ghx.encode_json([i*3+rng.randrange(2),rng.randrange(4),rng.randrange(400),"type"+str(i%5)]).encode()
                    if i:out.write(b",")
                    out.write(note);h.update(ghx.RECORD.pack(section,len(note)));h.update(note)
                out.write(b"]}")
            out.write(b"]}}")
        expected=h.hexdigest();paths={}
        for rev in (1,2):
            path=root/f"{rev}.ghx";ghx.pack(src,path,"fast",4096,rev==2,False,n);paths[rev]=path
        for rev in (3,4,6):
            path=root/f"{rev}.ghx";paged.pack(src,path,"fast",4096,4,True,n,False,rev>=4,1 if rev==6 else None);paths[rev]=path
        for rev in (5,7):
            path=root/f"{rev}.ghx";train_models.train(paths[rev-1],path,n,True);paths[rev]=path
        paths[8]=root/"8.ghx";grouped.reframe(paths[7],paths[8],(16,),n,True)
        for rev,path in sorted(paths.items()):
            v=validate_ghx if rev<3 else validate_paged
            report=v.validate(path,n)
            if report["record_sha256"]!=expected:raise ValueError("fixture mismatch")
            reference=call("records",path,"--max-notes",n)
            if hashlib.sha256(reference).hexdigest()!=expected:raise ValueError("reference mismatch")
            timings={}
            for workers in (1,2,4):
                opts=("--workers",workers,"--validation-buffer-mib",16 if workers==2 else 64,"--max-notes",n)
                start=perf_counter();result=json.loads(call("validate",path,*opts))
                timings[str(workers)]=perf_counter()-start
                if result!={"actual_notes":n,"valid":True}:raise ValueError("validation mismatch")
                if call("records",path,*opts)!=reference:raise ValueError("ordered parallel records differ")
            call("validate",path,"--workers",4,"--max-notes",n-1,ok=False)
            call("validate",path,"--workers",0,ok=False)
            call("validate",path,"--workers",5,ok=False)
            call("validate",path,"--validation-buffer-mib",15,ok=False)
            reader=ghx.Reader if rev<3 else paged.PagedReader
            with reader(path) as r:
                i=len(r.offsets)//2;offset=r.offsets[i];codec,count,size,checksum,payload=r.block_payload(i)
                # Flip a byte of the actual raw checksum, preserving the frame shape.
                def width(value):return max(1,(value.bit_length()+6)//7)
                check_at=offset+20 if rev<4 else offset+1+width(count)+width(size)
            bad=root/"bad.ghx";raw=bytearray(path.read_bytes());raw[check_at]^=1;bad.write_bytes(raw)
            for workers in (1,4):call("validate",bad,"--workers",workers,"--max-notes",n,ok=False)
            bad.unlink()
            print(json.dumps({"revision":rev,"notes":n,"record_sha256":expected,"workers_seconds":timings,"verified":True}),flush=True)
        empty=root/"empty.json";empty.write_text('{"song":{"notes":[]}}')
        archive=root/"empty.ghx";ghx.pack(empty,archive,"fast")
        if json.loads(call("validate",archive,"--workers",4,"--max-notes",0))["actual_notes"]!=0:raise ValueError("empty mismatch")
if __name__=="__main__":run(Path(sys.argv[1]).resolve())
