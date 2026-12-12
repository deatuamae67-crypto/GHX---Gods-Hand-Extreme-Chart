"""Cross-language checks for small sparse tag 53, including empty indexes."""
import hashlib
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import small_sparse_entropy_research as s
import wide_context_entropy_research as w
import compact_context_models_research as c
from test_small_sparse_entropy import fixture

def run(binary,n):
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);payload=root/"payload";digest=root/"sha256"
        cases=[(kind,*fixture(n,kind)) for kind in
               ("binary-rare","alternating","order2","order3","random64","uniform256")]
        cases.append(("short",*fixture(2,"alternating")))
        for kind,raw,ids,keys in cases:
            h=hashlib.sha256(raw).digest();digest.write_bytes(h);rng=random.Random(921)
            rows=len(ids)
            options=s.candidates(raw)
            assert len(options)==12
            for wire,info in options:
                stride=info["stride"];view=s.View(wire,len(raw))
                ordinals=[0,rows-1]+[i for i in (stride-1,stride,stride+1) if i<rows]+[rng.randrange(rows) for _ in range(100)]
                query=(" ".join(map(str,ordinals))+"\n").encode()
                expected=b"".join(w.REC.pack(keys[ids[i]][0],len(keys[ids[i]][1]))+keys[ids[i]][1] for i in ordinals)
                def call(data,mapped=False,ok=True,q=query):
                    offset=4093
                    payload.write_bytes(b"x"*offset+data+b"suffix" if mapped else data)
                    args=[str(binary),"53",str(payload),str(len(raw)),str(digest)]
                    if mapped:args.extend([str(offset),str(len(data))])
                    p=subprocess.run(args,input=q,capture_output=True,timeout=60)
                    if p.returncode!=(0 if ok else 1):
                        raise ValueError((kind,info,p.returncode,p.stderr[:1000]))
                    if ok:assert p.stdout==expected
                call(wire);call(wire,True)
                for bad in (wire[:-1],wire+b"\0",b"\0"*4+wire[4:],
                            wire[:10]+b"\x04"+wire[11:],wire[:13]+b"\x01"+wire[14:]):
                    call(bad,ok=False)
                if view.count:
                    start=len(wire)-len(view.index)
                    call(wire[:start]+b"\x21"+wire[start+1:],ok=False)
                call(wire,q=str(rows).encode(),ok=False)
                digest.write_bytes(bytes(32));call(wire,ok=False);digest.write_bytes(h)
                # Re-encode the exact probability metadata, forcing every
                # available representation including singleton mode.
                if rows==2 or kind=="alternating" and info["order"]==2 and stride==4096:
                    opts=[c.table_options(f,view.models[:j],small=True) for j,f in enumerate(view.models)]
                    defaults=[min(o,key=lambda b:(len(b),b)) for o in opts]
                    for j,options in enumerate(opts):
                        for option in options:
                            if option[0]!=7:continue
                            tables=defaults.copy();tables[j]=option;plain=b"".join(tables)
                            data=c.replace_model(wire,0,plain,len(plain))
                            assert s.View(data,len(raw)).models==view.models
                            call(data);call(data,True)
                    plain=b"\x07\xff"+b"\x04"*(len(view.models)-1)
                    call(c.replace_model(wire,0,plain,len(plain)),ok=False)
                print(json.dumps(dict(fixture=kind,notes=rows,queries=len(ordinals),verified=True,**info)),flush=True)
if __name__=="__main__":
    run(Path(sys.argv[1]).resolve(),int(sys.argv[2]) if len(sys.argv)>2 else 6000)
