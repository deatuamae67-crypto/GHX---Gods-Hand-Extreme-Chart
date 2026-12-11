"""Cross-language dictionary parity for each of the four wire modes."""
import hashlib
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import zlib
import ghx
import indexed_multisymbol_entropy_research as indexed
import compact_frequency_entropy_research as frequency
import compact_dictionary_entropy_research as d

def run(binary,n):
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);payload=root/"payload";digest=root/"sha256"
        for k in (3,17,256):
            rng=random.Random(921+k)
            ids=list(range(k))+[rng.randrange(k) for _ in range(n-k)]
            notes=[b'[123456789,1,0,"common metadata '+str(i).encode()+b'"]' for i in range(k)]
            records=[ghx.RECORD.pack(0,len(notes[i]))+notes[i] for i in ids]
            raw=b"".join(records);digest.write_bytes(hashlib.sha256(raw).digest())
            queries=[0,n-1,255,256]+[rng.randrange(n) for _ in range(100)]
            query=(" ".join(map(str,queries))+"\n").encode()
            expected=b"".join(records[i] for i in queries)
            def call(wire,mapped=False,ok=True):
                offset=4093
                payload.write_bytes(b"x"*offset+wire+b"suffix" if mapped else wire)
                args=[str(binary),"47",str(payload),str(len(raw)),str(digest)]
                if mapped:args.extend([str(offset),str(len(wire))])
                p=subprocess.run(args,input=query,capture_output=True,timeout=60)
                if (p.returncode==0)!=ok or p.returncode not in (0,1):
                    raise ValueError((k,mapped,p.returncode,p.stderr[:1000]))
                if ok:assert p.stdout==expected
            for original,info in indexed.candidates(raw,(256,4096)):
                parent,_=frequency.compact(original,len(raw))
                stride,body,index=d.split(parent,len(raw))
                _,pos=d.model_end(body,len(raw))
                keys,end=d.raw_keys(body,pos,k,len(raw))
                plain=d.serialize(keys);front=d.front_encode(keys)
                def frame(mode,data,nbytes=len(plain)):
                    b=body[:pos]+d.DICT.pack(mode,nbytes,len(data))+data+body[end:]
                    return d.HEADER.pack(stride,len(b))+b+index
                for mode,data in enumerate((plain,front,zlib.compress(plain),zlib.compress(front))):
                    wire=frame(mode,data)
                    assert d.expand(wire,len(raw))==parent
                    call(wire);call(wire,True)
                    call(wire[:-1],ok=False)
                for bad in (frame(255,plain),frame(0,plain+b"x"),
                            frame(1,front+b"x"),frame(2,zlib.compress(plain)+b"x"),
                            frame(2,zlib.compress(plain+b"x")),frame(3,zlib.compress(front+b"x")),
                            frame(1,b"\x81\x00"+front[1:]),frame(1,b"\x01"+front[1:]),
                            frame(0,plain,len(raw)+1)):
                    call(bad,ok=False)
                wire,meta=d.compact(parent,len(raw))
                call(wire,True)
                print(json.dumps(dict(tag=47,distinct=k,notes=n,stride=stride,
                    old_bytes=len(parent),compact_bytes=len(wire),
                    dictionary_mode=meta["mode"],all_four_modes_verified=True)),flush=True)
if __name__=="__main__":
    run(Path(sys.argv[1]).resolve(),int(sys.argv[2]) if len(sys.argv)>2 else 6000)
