"""Native conformance for sparse contextual tags 51/52."""
import hashlib
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import wide_context_entropy_research as w
import compact_context_models_research as c
from test_wide_context_entropy import fixture

def run(binary,n):
    covered=set()
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);payload=root/"payload";digest=root/"sha256"
        cases=[(k,kind,*fixture(n,k,kind)) for k,kind in
               ((257,"uniform"),(1024,"contextual"),(4096,"order2"),(257,"skewed"))]
        # All keys are explicit input records. Sequential first use then
        # a concentrated tail exercises empty and singleton contexts.
        ids=list(range(257))+[2,256,256]+[256]*(n-260);keys=[(0,b"[%d,1,0]"%i) for i in range(257)]
        raw=b"".join(w.REC.pack(0,len(keys[i][1]))+keys[i][1] for i in ids)
        cases.append((257,"singleton-context",raw,ids,keys))
        for k,kind,raw,ids,keys in cases:
            h=hashlib.sha256(raw).digest();digest.write_bytes(h);rng=random.Random(921+k)
            for original,info in w.candidates(raw):
                stride=info["stride"];v=w.View(original,len(raw))
                if kind=="singleton-context" and info["order"]==2:
                    assert any(65536 in f for f in v.models)
                    assert any(not any(f) for f in v.models)
                ordinals=[0,n-1]+[i for i in (stride-1,stride,stride+1) if i<n]+[rng.randrange(n) for _ in range(100)]
                query=(" ".join(map(str,ordinals))+"\n").encode()
                expected=b"".join(w.REC.pack(keys[ids[i]][0],len(keys[ids[i]][1]))+keys[ids[i]][1] for i in ordinals)
                def call(tag,wire,mapped=False,ok=True,q=query):
                    offset=4093
                    payload.write_bytes(b"x"*offset+wire+b"suffix" if mapped else wire)
                    args=[str(binary),str(tag),str(payload),str(len(raw)),str(digest)]
                    if mapped:args.extend([str(offset),str(len(wire))])
                    p=subprocess.run(args,input=q,capture_output=True,timeout=60)
                    if p.returncode!=(0 if ok else 1):
                        raise ValueError((tag,k,kind,stride,p.returncode,p.stderr[:1000]))
                    if ok:assert p.stdout==expected
                compact,meta=c.compact(original,len(raw))
                for tag,wire in ((51,original),(52,compact)):
                    call(tag,wire);call(tag,wire,True)
                    for bad in (wire[:-1],wire+b"\0",b"\0"*4+wire[4:],wire[:10]+b"\x03"+wire[11:],wire[:13]+b"\x01"+wire[14:]):
                        call(tag,bad,ok=False)
                    call(tag,wire,q=str(n).encode(),ok=False)
                    digest.write_bytes(bytes(32));call(tag,wire,ok=False);digest.write_bytes(h)
                # Force every representation available for these exact
                # trained models; no synthetic frequency substitution.
                opts=[c.table_options(f,v.models[:j]) for j,f in enumerate(v.models)]
                for j,f in enumerate(v.models):
                    for i,prior in enumerate(v.models[:j]):
                        if prior==f:opts[j].append(bytes((3,i)))
                defaults=[min(o,key=lambda b:(len(b),b)) for o in opts]
                for j,options in enumerate(opts):
                    for option in options:
                        mode=option[0]
                        if mode in covered:continue
                        tables=defaults.copy();tables[j]=option;model=b"".join(tables)
                        for fm,data in ((0,model),w.stored(model)):
                            wire=c.replace_model(original,fm,data,len(model))
                            assert c.View(wire,len(raw)).models==v.models
                            call(52,wire);call(52,wire,True)
                        covered.add(mode)
                # Invalid reference to a model which has not been parsed.
                model=b"\x03\x00"+b"\x04"*(len(v.models)-1)
                call(52,c.replace_model(original,0,model,len(model)),ok=False)
                print(json.dumps(dict(k=k,fixture=kind,notes=n,order=info["order"],stride=stride,
                    tag51_bytes=len(original),tag52_bytes=len(compact),queries=len(ordinals),verified=True)),flush=True)
        assert covered==set(range(7)),covered
        print(json.dumps(dict(model_modes=sorted(covered),verified=True)),flush=True)
if __name__=="__main__":
    run(Path(sys.argv[1]).resolve(),int(sys.argv[2]) if len(sys.argv)>2 else 6000)
