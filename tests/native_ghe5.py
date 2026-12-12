"""Independent native GHE5 dictionary conformance, including forced modes."""
import hashlib
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import explicit_id_profile_research as e
import extended_explicit_id_research as x
import compact_explicit_directory_research as c
import compact_explicit_dictionary_research as d
from test_explicit_id_profile import fixture


def run(binary):
    profiles=queries=rejected=0; modes=set()
    with tempfile.TemporaryDirectory() as tmp:
        payload=Path(tmp)/'payload'; digest=Path(tmp)/'digest'
        def exercise(wire,raw,ids,keys):
            nonlocal profiles,queries,rejected
            digest.write_bytes(hashlib.sha256(raw).digest())
            v=d.View(wire,len(raw));v.verify(digest.read_bytes())
            rng=random.Random(921);n=len(ids)
            ordinals=[0,n-1]+[i for i in (v.stride-1,v.stride,v.stride+1) if i<n]+[rng.randrange(n) for _ in range(100)]
            query=(' '.join(map(str,ordinals))+'\n').encode()
            expected=b''.join(e.REC.pack(keys[ids[i]][0],len(keys[ids[i]][1]))+keys[ids[i]][1] for i in ordinals)
            def call(body,mapped=False,ok=True):
                nonlocal queries,rejected
                offset=4093;payload.write_bytes(b'x'*offset+body+b'end' if mapped else body)
                args=[str(binary),str(payload),str(len(raw)),str(digest)]
                if mapped:args.extend([str(offset),str(len(body))])
                p=subprocess.run(args,input=query,capture_output=True,timeout=60)
                if p.returncode!=(0 if ok else 1):raise ValueError((p.returncode,p.stderr[:1000],body[:28].hex()))
                if ok:
                    assert p.stdout==expected;queries+=len(ordinals)
                else:rejected+=1
            call(wire);call(wire,True);profiles+=1
            for bad in (wire[:-1],wire+b'x',b'BAD!'+wire[4:]):call(bad,ok=False)
            digest.write_bytes(bytes(32));call(wire,ok=False);digest.write_bytes(hashlib.sha256(raw).digest())
            return call
        for k,kind in ((1,'cycle'),(2,'cycle'),(3,'rare'),(256,'uniform'),(1024,'rare'),(4096,'rare')):
            raw,ids,keys=fixture(5003,k,kind)
            for wire,_ in d.candidates(raw,(256,4096,65536)):
                exercise(wire,raw,ids,keys)
        # Force transforms over exact first-use keys, including identical
        # note bytes in distinct sections and maximum u32 section numbers.
        keys=[(0,b'[0,1,0]'),(127,b'[0,1,0]'),(128,b'[0,1,0]'),(0xffffffff,b'[0,1,0]')]
        keys.extend((0xffffffff,b'[123456789,1,0,"shared prefix '+str(i).encode()+b'"]') for i in range(252))
        ids=list(range(len(keys)))+list(range(256))*23
        raw=b''.join(e.REC.pack(keys[i][0],len(keys[i][1]))+keys[i][1] for i in ids)
        parent,_=c.candidates(raw,(4096,))[0];old=c.View(parent,len(raw));fields=list(e.HEAD.unpack_from(parent));start=e.HEAD.size+fields[7]
        def frame(mode,body):
            f=fields.copy();f[0]=d.MAGIC;f[2]=mode;f[7]=len(body)
            return e.HEAD.pack(*f)+body+parent[start:]
        for variant in (0,1):
            plain=d.transform(old.keys,variant)
            options=[(0,plain)]
            for codec in x.CODECS:
                middle=x.encode_single(codec,plain)
                if len(middle)>=len(plain):continue
                options.append((codec,middle))
                for outer in x.CODECS:
                    if outer==codec:continue
                    body=e.U32.pack(len(middle))+x.encode_single(outer,middle)
                    if len(body)<len(middle):options.append((codec|(outer<<4),body))
            for mode,data in options:
                body=bytes((variant,))+(d.varint(len(plain)) if mode else b'')+data
                if len(body)>fields[6]:continue
                wire=frame(d.FLAG|mode,body);call=exercise(wire,raw,ids,keys);modes.add((variant,mode))
                call(frame(d.FLAG|mode,b'\xff'+body[1:]),ok=False)
                call(frame(d.FLAG|mode,body[:-1]),ok=False)
                if mode:
                    call(frame(d.FLAG|mode,bytes((variant,))+b'\x80\0'+data),ok=False)
                else:
                    call(frame(d.FLAG,bytes((variant,))+b'\x80\0'+plain[1:]),ok=False)
                    call(frame(d.FLAG,bytes((variant,))+b'\xff'*4+b'\x10'+plain[1:]),ok=False)
                    if variant:
                        call(frame(d.FLAG,b'\x01\x00\x01'+plain[2:]),ok=False)
                # The transform flag is dictionary-only.
                bad=bytearray(wire);v=d.View(wire,len(raw));bad[e.HEAD.size+len(body)+len(v.directory)]=128
                call(bytes(bad),ok=False)
                call(b'GHE4'+wire[4:],ok=False)
        assert all((v,m) in modes for v in (0,1) for m in range(7)),modes
    print(json.dumps(dict(payloads=profiles,ordinal_queries=queries,rejected_cases=rejected,forced_modes=sorted(modes),verified=True)),flush=True)


if __name__=='__main__':run(Path(sys.argv[1]).resolve())
