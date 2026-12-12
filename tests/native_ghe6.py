"""Native GHE6 direct header parsing conformance and rejection tests."""
import hashlib
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import explicit_id_profile_research as e
import compact_explicit_dictionary_research as d
import compact_explicit_header_research as h
from test_explicit_id_profile import fixture


def run(binary):
    profiles=queries=rejected=0
    with tempfile.TemporaryDirectory() as tmp:
        payload=Path(tmp)/'payload';digest=Path(tmp)/'digest'
        cases=[fixture(5003,k,kind) for k,kind in ((1,'cycle'),(2,'cycle'),(3,'rare'),(256,'uniform'),(1024,'rare'),(4096,'rare'))]
        cases.append(fixture(3,3,'cycle'))
        for raw,ids,keys in cases:
            digest.write_bytes(hashlib.sha256(raw).digest());n=len(ids)
            for parent,_ in d.candidates(raw,(256,4096,65536)):
                wire=h.compact(parent,len(raw));v=h.View(wire,len(raw));rng=random.Random(921)
                ordinals=[0,n-1]+[i for i in (v.stride-1,v.stride,v.stride+1) if i<n]+[rng.randrange(n) for _ in range(100)]
                query=(' '.join(map(str,ordinals))+'\n').encode()
                expected=b''.join(e.REC.pack(keys[ids[i]][0],len(keys[ids[i]][1]))+keys[ids[i]][1] for i in ordinals)
                def call(body,mapped=False,ok=True,q=query):
                    nonlocal queries,rejected
                    offset=4093;payload.write_bytes(b'x'*offset+body+b'end' if mapped else body)
                    args=[str(binary),str(payload),str(len(raw)),str(digest)]
                    if mapped:args.extend([str(offset),str(len(body))])
                    p=subprocess.run(args,input=q,capture_output=True,timeout=60)
                    if p.returncode!=(0 if ok else 1):raise ValueError((p.returncode,p.stderr[:1000],body[:28].hex()))
                    if ok:
                        assert p.stdout==expected;queries+=len(ordinals)
                    else:rejected+=1
                call(wire);call(wire,True);profiles+=1
                _,end=d.read_var(wire,6)
                for bad in (wire[:-1],wire+b'x',wire[:5]+b'\xff'+wire[6:],
                            wire[:6]+b'\x00'+wire[end:],wire[:6]+d.varint(4097)+wire[end:],
                            wire[:6]+b'\x80\x00'+wire[end:],wire[:6]+b'\xff'*4+b'\x10'+wire[end:]):
                    call(bad,ok=False)
                for i in range(v.header_size):call(wire[:i],ok=False)
                call(wire,q=str(n).encode(),ok=False)
                digest.write_bytes(bytes(32));call(wire,ok=False);digest.write_bytes(hashlib.sha256(raw).digest())
    print(json.dumps(dict(payloads=profiles,ordinal_queries=queries,rejected_cases=rejected,verified=True)),flush=True)


if __name__=='__main__':run(Path(sys.argv[1]).resolve())
