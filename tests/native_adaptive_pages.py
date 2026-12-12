"""Check selected GHE6 pages against the existing native reader."""
import hashlib
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import adaptive_explicit_pages_research as p
import explicit_id_profile_research as e
from test_explicit_id_profile import fixture


def run(binary):
    with tempfile.TemporaryDirectory() as tmp:
        payload=Path(tmp)/'payload';digest=Path(tmp)/'digest'
        for k,kind,budget in ((1,'cycle',512),(2,'uniform',512),(256,'uniform',4096),(1024,'rare',4096)):
            raw,ids,keys=fixture(100000,k,kind);n=len(ids)
            tag,wire,info=p.choose(raw,max_page_bytes=budget)
            rng=random.Random(921);s=info['stride']
            ordinals=[0,n-1,s-1,s,s+1]+[rng.randrange(n) for _ in range(200)]
            expected=b''.join(e.REC.pack(keys[ids[i]][0],len(keys[ids[i]][1]))+keys[ids[i]][1] for i in ordinals)
            digest.write_bytes(hashlib.sha256(raw).digest())
            query=(' '.join(map(str,ordinals))+'\n').encode()
            for mapped in (False,True):
                offset=4093;payload.write_bytes(b'x'*offset+wire+b'end' if mapped else wire)
                args=[str(binary),str(payload),str(len(raw)),str(digest)]
                if mapped:args.extend([str(offset),str(len(wire))])
                result=subprocess.run(args,input=query,capture_output=True,timeout=60)
                if result.returncode or result.stdout!=expected:raise ValueError((result.returncode,result.stderr[:1000]))
            print(json.dumps(dict(k=k,fixture=kind,budget=budget,stride=s,payload_bytes=len(wire),max_raw_page_bytes=info['max_raw_page_bytes'],queries=2*len(ordinals),verified=True)),flush=True)


if __name__=='__main__':run(Path(sys.argv[1]).resolve())
