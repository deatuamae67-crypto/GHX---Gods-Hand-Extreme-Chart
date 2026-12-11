"""Native tag-46 conformance, including forced valid model representations."""
import hashlib
import json
from pathlib import Path
import random
import struct
import subprocess
import sys
import tempfile
import ghx
import indexed_multisymbol_entropy_research as indexed
import compact_frequency_entropy_research as compact
import adaptive_entropy_index_research as adaptive
import multisymbol_entropy_research as multi

def representations(f,p,previous):
    k=len(f);res=[v-1 for v in f[:-1]]
    width=max(res).bit_length()
    pairs=[(i,v-1) for i,v in enumerate(f) if v!=1]
    table=sorted(set(f));ids=[table.index(v) for v in f]
    result={
        0:b"\0"+struct.pack("<"+"H"*(k-1),*f[:-1]),
        1:bytes((1,width))+adaptive.pack(res,width),
        2:b"\2"+struct.pack("<H",len(pairs))+b"".join(bytes((i,))+struct.pack("<H",v) for i,v in pairs),
        5:b"\5"+struct.pack("<H",len(table))+struct.pack("<"+"H"*len(table),*table)+adaptive.pack(ids,(len(table)-1).bit_length())
    }
    if f==previous:result[3]=b"\3"
    if f==multi.normalize([0]*k,p):result[4]=b"\4"
    return result

def run(binary,n):
    covered=set()
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);payload=root/"payload";digest=root/"sha256"
        for k in (3,17,256):
            rng=random.Random(921+k)
            ids=([0,1,0,2,1,1,2,2,0]*(n//9)) if k==3 else list(range(k))+[rng.randrange(k) for _ in range(n-k)]
            notes=[b"[%d,1,0]"%i for i in range(k)]
            records=[ghx.RECORD.pack(0,len(notes[i]))+notes[i] for i in ids]
            raw=b"".join(records);digest.write_bytes(hashlib.sha256(raw).digest())
            rows=len(ids);queries=[0,rows-1,255,256]+[rng.randrange(rows) for _ in range(100)]
            query=(" ".join(map(str,queries))+"\n").encode();expected=b"".join(records[i] for i in queries)
            def call(wire,mapped=False,ok=True):
                offset=4093
                payload.write_bytes(b"x"*offset+wire+b"suffix" if mapped else wire)
                args=[str(binary),"46",str(payload),str(len(raw)),str(digest)]
                if mapped:args.extend([str(offset),str(len(wire))])
                p=subprocess.run(args,input=query,capture_output=True,timeout=60)
                if (p.returncode==0)!=ok or p.returncode not in (0,1):
                    raise ValueError((k,mapped,p.returncode,p.stderr[:1000]))
                if ok:assert p.stdout==expected
            for old,info in indexed.candidates(raw,(256,4096)):
                v=indexed.View(old,len(raw));best,meta=compact.compact(old,len(raw))
                assert compact.expand(best,len(raw))==old
                call(best);call(best,True)
                for bad in (best[:-1],best+b"\0",b"\0"*4+best[4:]):
                    call(bad,ok=False)
                # Re-encode each individual model using all valid modes;
                # the independent Python inverse must recover exactly tag 45.
                options=[representations(f,v.p,v.models[j-1] if j else None) for j,f in enumerate(v.models)]
                pos=multi.HEAD.size+2*k*len(v.models)
                default=[compact.pack_model(f,v.p,v.models[j-1] if j else None) for j,f in enumerate(v.models)]
                for j,choices in enumerate(options):
                    for mode,model in choices.items():
                        if mode in covered:continue
                        tables=default.copy();tables[j]=model
                        body=v.body[:multi.HEAD.size]+b"".join(tables)+v.body[pos:]
                        wire=indexed.HEADER.pack(v.stride,len(body))+body+v.index
                        assert compact.expand(wire,len(raw))==old
                        call(wire);call(wire,True);covered.add(mode)
                print(json.dumps(dict(tag=46,distinct=k,notes=rows,stride=v.stride,
                    old_bytes=len(old),compact_bytes=len(best),verified=True)),flush=True)
        assert covered==set(range(6)),covered
        print(json.dumps(dict(frequency_modes=sorted(covered),verified=True)),flush=True)
if __name__=="__main__":run(Path(sys.argv[1]).resolve(),int(sys.argv[2]) if len(sys.argv)>2 else 6000)
