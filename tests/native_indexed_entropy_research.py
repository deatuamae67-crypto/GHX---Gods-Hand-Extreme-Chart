"""Cross-language native selective lookup conformance for tags 43/44."""
import hashlib
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
from time import perf_counter
import ghx
import compact_entropy_index_research as compact
import adaptive_entropy_index_research as adaptive
import indexed_binary_entropy_benchmark as fixtures

def run(binary,n):
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);payload=root/"payload";digest=root/"sha256"
        for kind in fixtures.CASES:
            raw,ids,keys=fixtures.fixture(n,kind)
            digest.write_bytes(hashlib.sha256(raw).digest())
            rng=random.Random(921);ordinals=[0,n-1]+[rng.randrange(n) for _ in range(500)]
            for stride in compact.STRIDES:
                indices=ordinals+[i for i in (stride-1,stride,stride+1) if i<n]
                data=(" ".join(map(str,indices))+"\n").encode()
                expected=b"".join(ghx.RECORD.pack(keys[ids[i]][0],len(keys[ids[i]][1]))+keys[ids[i]][1] for i in indices)
                options=[]
                for wire,_ in compact.candidates(raw,(stride,)):
                    options.append((43,wire))
                    a=adaptive.adapt(wire,len(raw))
                    if a is not None:options.append((44,a[0]))
                assert options
                def call(wire,tag,queries=data,ok=True):
                    payload.write_bytes(wire)
                    p=subprocess.run([str(binary),str(tag),str(payload),str(len(raw)),str(digest)],
                                     input=queries,capture_output=True,timeout=60)
                    if (p.returncode==0)!=ok or p.returncode not in (0,1):
                        raise ValueError((tag,p.returncode,p.stderr[:1000]))
                    return p.stdout
                for tag,wire in options:
                    start=perf_counter();actual=call(wire,tag);elapsed=perf_counter()-start
                    assert actual==expected
                    for bad in (wire[:-1],wire+b"\0",b"\0"*4+wire[4:]):
                        call(bad,tag,ok=False)
                    call(wire,tag,str(n).encode(),ok=False)
                    digest.write_bytes(b"\0"*32)
                    call(wire,tag,ok=False)
                    digest.write_bytes(hashlib.sha256(raw).digest())
                    print(json.dumps(dict(fixture=kind,notes=n,tag=tag,stride=stride,
                        payload_bytes=len(wire),queries=len(indices),verified=True,
                        cli_verify_and_query_seconds=elapsed)),flush=True)
if __name__=="__main__":run(Path(sys.argv[1]).resolve(),int(sys.argv[2]) if len(sys.argv)>2 else 6000)
