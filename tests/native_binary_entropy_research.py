"""Cross-language research tag 40, no production GHX dispatch."""
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
from time import perf_counter
import ghx
import binary_symbol_entropy_research as reference

def run(binary):
    rng=random.Random(921)
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);raw_path=root/"raw";payload_path=root/"payload"
        def call(*args,ok=True):
            result=subprocess.run([str(binary),*map(str,args)],capture_output=True,timeout=300)
            if (result.returncode==0)!=ok:
                raise ValueError((args,result.returncode,result.stderr[:500]))
        cases=(
            ("two",bytes([0,1])),
            ("alternating",bytes([0,1])*5000),
            ("skewed",bytes([0,1]+[int(rng.randrange(100)==0) for _ in range(9998)])),
            ("uniform",bytes([0,1]+[rng.getrandbits(1) for _ in range(9998)])),
            ("rare",bytes([0]*99999+[1])),
        )
        keys=((0,br'[1e-2,1,-0.00,"\u0041\/"]'),(2,b"[0,1,0]"))
        for name,ids in cases:
            raw=b"".join(ghx.RECORD.pack(keys[i][0],len(keys[i][1]))+keys[i][1] for i in ids)
            raw_path.write_bytes(raw)
            options=reference.candidates(raw)
            if not options:raise ValueError("missing reference options")
            for payload,info in options:
                payload_path.write_bytes(payload);call("--decode",payload_path,raw_path)
            start=perf_counter();call("--encode",raw_path,payload_path)
            elapsed=perf_counter()-start;payload=payload_path.read_bytes()
            if reference.decode(payload,len(raw))!=raw or reference.decode_independent(payload,len(raw))!=raw:
                raise ValueError("native cross-language mismatch")
            for bad in (payload[:-1],payload+b"\0",bytes([255])+payload[1:],
                        payload[:1]+(reference.MAX+1).to_bytes(4,"little")+payload[5:]):
                payload_path.write_bytes(bad);call("--decode",payload_path,raw_path,ok=False)
            raw_path.write_bytes(raw[:-1]);payload_path.write_bytes(payload)
            call("--decode",payload_path,raw_path,ok=False)
            print(json.dumps(dict(fixture=name,notes=len(ids),native_payload_bytes=len(payload),
                python_best_payload_bytes=min(len(w) for w,_ in options),
                native_cli_encode_seconds=elapsed,verified=True)),flush=True)
        for notes in ((b"[0,1,0]",)*10,(b"[0,1,0]",b"[1,1,0]",b"[2,1,0]")):
            raw_path.write_bytes(b"".join(ghx.RECORD.pack(0,len(n))+n for n in notes))
            call("--encode",raw_path,payload_path,ok=False)
if __name__=="__main__":run(Path(sys.argv[1]).resolve())
