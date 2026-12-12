"""Native conformance of wide-alphabet tags 49/50 (owned and mapped)."""
import hashlib
import json
from pathlib import Path
import random
import struct
import subprocess
import sys
import tempfile
import zlib
import wide_entropy_research as w
import compact_wide_index_research as c
from test_wide_entropy import fixture

def run(binary,n):
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);payload=root/"payload";digest=root/"digest"
        for k in (257,1024,4096):
            for skewed in (False,True):
                raw,ids,keys=fixture(n,k,skewed);h=hashlib.sha256(raw).digest()
                digest.write_bytes(h);rng=random.Random(k)
                for old,meta in w.candidates(raw):
                    stride=meta["stride"];compact,_=c.compact(old,len(raw))
                    ordinals=[0,n-1]+[i for i in (stride-1,stride,stride+1) if i<n]+[rng.randrange(n) for _ in range(100)]
                    query=(" ".join(map(str,ordinals))+"\n").encode()
                    expected=b"".join(w.REC.pack(keys[ids[i]][0],len(keys[ids[i]][1]))+keys[ids[i]][1] for i in ordinals)
                    def call(tag,data,mapped=False,ok=True,q=query):
                        offset=4093
                        payload.write_bytes(b"x"*offset+data+b"suffix" if mapped else data)
                        args=[str(binary),str(tag),str(payload),str(len(raw)),str(digest)]
                        if mapped:args.extend([str(offset),str(len(data))])
                        p=subprocess.run(args,input=q,capture_output=True,timeout=60)
                        if p.returncode!=(0 if ok else 1):
                            raise ValueError((tag,k,skewed,stride,p.returncode,p.stderr[:1000]))
                        if ok:assert p.stdout==expected
                    for tag,wire in ((49,old),(50,compact)):
                        call(tag,wire);call(tag,wire,True)
                        for bad in (wire[:-1],wire+b"\0",b"\0"*4+wire[4:],
                                    wire[:10]+b"\xff"+wire[11:],wire[:11]+b"\xff"+wire[12:]):
                            call(tag,bad,ok=False)
                        call(tag,wire,q=str(n).encode(),ok=False)
                        digest.write_bytes(bytes(32));call(tag,wire,ok=False);digest.write_bytes(h)
                    print(json.dumps(dict(k=k,skewed=skewed,notes=n,stride=stride,
                        tag49_bytes=len(old),tag50_bytes=len(compact),queries=len(ordinals),verified=True)),flush=True)
        # Uniform exact model permits forced valid raw, compressed and
        # implicit representations, independently of candidate selection.
        k=257;rows=k*2;notes=[b"[%d,1,0]"%i for i in range(k)]
        raw=b"".join(w.REC.pack(0,len(notes[i%k]))+notes[i%k] for i in range(rows))
        digest.write_bytes(hashlib.sha256(raw).digest())
        old,_=w.candidates(raw,(256,))[0];v=w.View(old,len(raw))
        header=list(w.HEAD.unpack_from(old));rawmodel=struct.pack("<"+"H"*(k-1),*v.f[:-1])
        dictionary=b"".join(w.U32.pack(len(key))+key for key in v.keys)
        expected=raw[:8+len(notes[0])]
        for fm,model in ((0,rawmodel),(1,zlib.compress(rawmodel)),(2,b"")):
            for dm,stored in ((0,dictionary),(1,zlib.compress(dictionary))):
                header[3:8]=[fm,dm,len(model),len(stored),len(dictionary)]
                wire=w.HEAD.pack(*header)+model+stored+v.stream+v.index
                assert w.decode(wire,len(raw))==raw
                for tag,body in ((49,wire),(50,c.compact(wire,len(raw))[0])):
                    payload.write_bytes(body)
                    p=subprocess.run([str(binary),str(tag),str(payload),str(len(raw)),str(digest)],
                        input=b"0\n",capture_output=True,timeout=60)
                    assert p.returncode==0 and p.stdout==expected,(fm,dm,tag,p.stderr[:1000])
        print(json.dumps(dict(model_modes=3,dictionary_modes=2,verified=True)),flush=True)

if __name__=="__main__":
    run(Path(sys.argv[1]).resolve(),int(sys.argv[2]) if len(sys.argv)>2 else 6000)
