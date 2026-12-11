"""Native mapped payload conformance: unaligned and >4 GiB offsets."""
import hashlib
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import ghx
import compact_entropy_index_research as compact
import adaptive_entropy_index_research as adaptive
import indexed_binary_entropy_benchmark as fixtures

def run(binary):
    n=6000;raw,ids,keys=fixtures.fixture(n,"skewed")
    rng=random.Random(921);ordinals=[0,255,256,n-1]+[rng.randrange(n) for _ in range(100)]
    query=(" ".join(map(str,ordinals))+"\n").encode()
    expected=b"".join(ghx.RECORD.pack(keys[ids[i]][0],len(keys[ids[i]][1]))+keys[ids[i]][1] for i in ordinals)
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);path=root/"payload";digest=root/"sha256"
        digest.write_bytes(hashlib.sha256(raw).digest())
        def call(tag,offset=None,length=None,ok=True):
            args=[str(binary),str(tag),str(path),str(len(raw)),str(digest)]
            if offset is not None:args.extend([str(offset),str(length)])
            p=subprocess.run(args,input=query,capture_output=True,timeout=60)
            if (p.returncode==0)!=ok or p.returncode not in (0,1):
                raise ValueError((args,p.returncode,p.stderr[:1000]))
            if ok:assert p.stdout==expected
        for w,_ in compact.candidates(raw,(256,)):
            a=adaptive.adapt(w,len(raw))
            for tag,wire in [(43,w),(44,a[0])]:
                path.write_bytes(wire);call(tag)
                for offset in (0,3,4093,65533):
                    path.write_bytes(b"x"*offset+wire+b"suffix")
                    call(tag,offset,len(wire))
                    call(tag,offset,len(wire)-1,False)
                    call(tag,offset,len(wire)+1,False)
                    call(tag,offset,0,False)
                    call(tag,path.stat().st_size,1,False)
                    call(tag,2**64-1,len(wire),False)
                # Sparse >4 GiB fixture on POSIX. Do not allocate a huge
                # non-sparse file on a Windows runner.
                if sys.platform.startswith("linux"):
                    offset=2**32+4093
                    with path.open("wb") as f:
                        f.seek(offset);f.write(wire)
                    call(tag,offset,len(wire))
                    call(tag,offset,len(wire)+1,False)
                print(json.dumps(dict(tag=tag,notes=n,queries=len(ordinals),
                    payload_bytes=len(wire),unaligned_offsets_verified=True,
                    above_4gib_verified=sys.platform.startswith("linux"))),flush=True)
if __name__=="__main__":run(Path(sys.argv[1]).resolve())
