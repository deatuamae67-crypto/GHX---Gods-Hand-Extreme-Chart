"""Native tag-45 parity for both owned and mapped readers."""
import hashlib
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
from time import perf_counter
import ghx
import indexed_multisymbol_entropy_research as indexed

def run(binary,n):
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);payload=root/"payload";digest=root/"sha256"
        for k in (3,17,256):
            rng=random.Random(921+k)
            ids=list(range(k))+[rng.randrange(k) for _ in range(n-k)]
            keys=[(i//64,b"[%d,1,0]"%i) for i in range(k)]
            def record(i):
                section,note=keys[ids[i]]
                return ghx.RECORD.pack(section,len(note))+note
            raw=b"".join(record(i) for i in range(n));expected_digest=hashlib.sha256(raw).digest()
            digest.write_bytes(expected_digest)
            ordinals=[0,n-1]+[rng.randrange(n) for _ in range(500)]
            for wire,info in indexed.candidates(raw):
                stride=info["checkpoint_stride"]
                indices=ordinals+[i for i in (stride-1,stride,stride+1) if i<n]
                queries=(" ".join(map(str,indices))+"\n").encode()
                expected=b"".join(record(i) for i in indices)
                def call(data,offset=None,length=None,query=queries,ok=True):
                    payload.write_bytes(data)
                    args=[str(binary),"45",str(payload),str(len(raw)),str(digest)]
                    if offset is not None:args.extend([str(offset),str(length)])
                    start=perf_counter()
                    p=subprocess.run(args,input=query,capture_output=True,timeout=60)
                    elapsed=perf_counter()-start
                    if (p.returncode==0)!=ok or p.returncode not in (0,1):
                        raise ValueError((k,stride,p.returncode,p.stderr[:1000]))
                    if ok:assert p.stdout==expected
                    return elapsed
                owned=call(wire)
                offset=4093;container=b"x"*offset+wire+b"suffix"
                mapped=call(container,offset,len(wire))
                call(container,offset,len(wire)-1,ok=False)
                call(container,offset,len(wire)+1,ok=False)
                for bad in (wire[:-1],wire+b"\0",b"\0"*4+wire[4:]):
                    call(bad,ok=False)
                call(wire,query=str(n).encode(),ok=False)
                digest.write_bytes(bytes(32));call(wire,ok=False);digest.write_bytes(expected_digest)
                print(json.dumps(dict(tag=45,distinct=k,notes=n,stride=stride,
                    precision=info["precision"],contexts=info["contexts"],
                    payload_bytes=len(wire),queries=len(indices),verified=True,
                    owned_cli_seconds=owned,mapped_cli_seconds=mapped)),flush=True)

if __name__=="__main__":
    run(Path(sys.argv[1]).resolve(),int(sys.argv[2]) if len(sys.argv)>2 else 6000)
