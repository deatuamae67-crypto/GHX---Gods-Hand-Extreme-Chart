"""Independent native reader conformance for GHE1..4."""
import hashlib
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import explicit_id_profile_research as e
import layered_explicit_id_research as g
import extended_explicit_id_research as x
import compact_explicit_directory_research as c
from test_explicit_id_profile import fixture


def run(binary, n):
    profiles = 0; queries = 0; rejected = 0; modes = set()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp); payload = root/'payload'; digest = root/'digest'
        def exercise(wire, raw, ids, keys, stride):
            nonlocal profiles, queries, rejected
            h=hashlib.sha256(raw).digest(); digest.write_bytes(h)
            rng=random.Random(921); rows=len(ids)
            ordinals=[0,rows-1]+[i for i in (stride-1,stride,stride+1) if i<rows]+[rng.randrange(rows) for _ in range(100)]
            query=(' '.join(map(str,ordinals))+'\n').encode()
            expected=b''.join(e.REC.pack(keys[ids[i]][0],len(keys[ids[i]][1]))+keys[ids[i]][1] for i in ordinals)
            def call(body,mapped=False,ok=True,q=query):
                nonlocal queries,rejected
                offset=4093
                payload.write_bytes(b'x'*offset+body+b'suffix' if mapped else body)
                args=[str(binary),str(payload),str(len(raw)),str(digest)]
                if mapped:args.extend([str(offset),str(len(body))])
                p=subprocess.run(args,input=q,capture_output=True,timeout=60)
                if p.returncode!=(0 if ok else 1):raise ValueError((wire[:4],stride,p.returncode,p.stderr[:1000]))
                if ok:
                    assert p.stdout==expected
                    queries+=len(ordinals)
                else:rejected+=1
            call(wire);call(wire,True);profiles+=1
            for bad in (wire[:-1],wire+b'x',b'BAD!'+wire[4:],wire[:4]+b'\0'+wire[5:]):call(bad,ok=False)
            call(wire,q=str(rows).encode(),ok=False)
            digest.write_bytes(bytes(32));call(wire,ok=False);digest.write_bytes(h)
            return call
        for k,kind in ((1,'cycle'),(2,'cycle'),(3,'rare'),(256,'uniform'),(1024,'rare'),(4096,'rare')):
            raw,ids,keys=fixture(n,k,kind)
            strides=(256,4096) if n<=6000 else (4096,65536)
            for module in (e,g,x):
                valid=tuple(s for s in strides if s in module.STRIDES)
                for wire,meta in module.candidates(raw,valid):
                    exercise(wire,raw,ids,keys,meta['stride'])
                    if module is x:
                        exercise(c.compact(wire,len(raw)),raw,ids,keys,meta['stride'])
        # Force every single byte codec and every shrinking ordered pair
        # over a genuine explicit ID page. No substitution of note counts.
        rows=65536;raw,ids,keys=fixture(rows,256,'cycle');page=e.pack_ids(ids,8)
        dictionary=b''.join(e.U32.pack(4+len(note))+e.U32.pack(section)+note for section,note in keys)
        options=[(0,page)]
        for inner in x.CODECS:
            middle=x.encode_single(inner,page)
            options.append((inner,middle))
            for outer in x.CODECS:
                if inner==outer:continue
                body=e.U32.pack(len(middle))+x.encode_single(outer,middle)
                if len(body)<len(middle):options.append((inner|(outer<<4),body))
        for mode,body in options:
            def frame(m, b):
                stored=bytes([m])+b
                return e.HEAD.pack(b'GHE3',8,0,256,rows,65536,len(dictionary),len(dictionary),len(stored))+dictionary+e.U32.pack(0)+e.U32.pack(len(stored))+stored
            wire=frame(mode,body)
            call=exercise(wire,raw,ids,keys,65536)
            exercise(c.compact(wire,len(raw)),raw,ids,keys,65536)
            # Reframe malformed components so their outer extents remain
            # consistent, forcing the native byte-codec checks themselves.
            call(frame(255,body),ok=False)
            if mode:
                call(frame(mode,body[:-1]),ok=False)
                call(frame(mode,body+b'x'),ok=False)
                if mode>6:
                    call(frame(mode,bytes(4)+body[4:]),ok=False)
                    call(frame(mode,e.U32.pack(len(page))+body[4:]),ok=False)
            modes.add(mode)
        assert set(range(7))<=modes and any(m>6 for m in modes)
        raw,ids,keys=fixture(3,3,'cycle')
        wire,_=x.candidates(raw,(256,))[0]
        exercise(c.compact(wire,len(raw)),raw,ids,keys,256)
    print(json.dumps(dict(notes_per_fixture=n,payloads=profiles,ordinal_queries=queries,rejected_cases=rejected,forced_modes=sorted(modes),verified=True)),flush=True)


if __name__=='__main__':
    run(Path(sys.argv[1]).resolve(),int(sys.argv[2]) if len(sys.argv)>2 else 5003)
