"""Native conformance for tag 48, with exact owned and mapped queries."""
import hashlib
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
from time import perf_counter
import ghx
import higher_order_entropy_research as h
from higher_order_entropy_benchmark import fixture,CASES

def run(binary,n):
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);payload=root/"payload";digest=root/"sha256"
        for kind in CASES:
            raw,ids,keys=fixture(n,kind)
            expected_digest=hashlib.sha256(raw).digest()
            digest.write_bytes(expected_digest)
            rng=random.Random(921)
            ordinals=[0,n-1]+[rng.randrange(n) for _ in range(300)]
            options=h.candidates(raw)
            assert len(options)==9
            for wire,info in options:
                stride=info["stride"]
                queries=ordinals+[i for i in (stride-1,stride,stride+1) if i<n]
                q=(" ".join(map(str,queries))+"\n").encode()
                expected=b"".join(ghx.RECORD.pack(keys[ids[i]][0],len(keys[ids[i]][1]))+keys[ids[i]][1] for i in queries)
                def call(data,offset=None,length=None,query=q,ok=True):
                    payload.write_bytes(data)
                    args=[str(binary),"48",str(payload),str(len(raw)),str(digest)]
                    if offset is not None:args.extend([str(offset),str(length)])
                    start=perf_counter()
                    p=subprocess.run(args,input=query,capture_output=True,timeout=60)
                    elapsed=perf_counter()-start
                    if p.returncode!=(0 if ok else 1):
                        raise ValueError((kind,info,p.returncode,p.stderr[:1000]))
                    if ok:assert p.stdout==expected
                    return elapsed
                owned=call(wire)
                offset=4093;container=b"x"*offset+wire+b"suffix"
                mapped=call(container,offset,len(wire))
                call(container,offset,len(wire)-1,ok=False)
                call(container,offset,len(wire)+1,ok=False)
                for bad in (wire[:-1],wire+b"\0",b"\0"*4+wire[4:],
                            wire[:9]+bytes([4])+wire[10:],
                            wire[:8]+bytes([8])+wire[9:]):
                    call(bad,ok=False)
                call(wire,query=str(n).encode(),ok=False)
                digest.write_bytes(bytes(32));call(wire,ok=False);digest.write_bytes(expected_digest)
                print(json.dumps(dict(tag=48,fixture=kind,notes=n,queries=len(queries),
                    owned_cli_seconds=owned,mapped_cli_seconds=mapped,verified=True,**info)),flush=True)
if __name__=="__main__":
    run(Path(sys.argv[1]).resolve(),int(sys.argv[2]) if len(sys.argv)>2 else 6000)
