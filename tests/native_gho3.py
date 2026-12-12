"""Cross-language GHO3 metadata conformance; no synthetic note generation."""
import hashlib
import io
import json
from pathlib import Path
import random
import struct
import subprocess
import sys
import tempfile
import zlib
import compact_global_ordinal_research as g
from compact_global_ordinal_benchmark import points


def run(binary):
    rng=random.Random(921)
    fixtures=([],[100000],[8192]*128,[rng.randrange(1,16384) for _ in range(4096)])
    profiles=queries=rejected=0; modes=set()
    with tempfile.TemporaryDirectory() as tmp:
        index=Path(tmp)/'index';expected=Path(tmp)/'expected'
        def exercise(wire,items,binding):
            nonlocal profiles,queries,rejected
            bind=struct.pack('<QQQ32s32s',*(binding[k] for k in ('total','blocks','source_size','source_hash','record_hash')))
            original=bind+b''.join(items);expected.write_bytes(original)
            query=(' '.join(map(str,range(len(items))))+'\n').encode()
            output=b''.join(items)
            def call(body,offset=0,ok=True,q=query,length=None):
                nonlocal queries,rejected
                index.write_bytes(b'x'*offset+body+(b'end' if offset else b''))
                p=subprocess.run([str(binary),str(index),str(expected),str(offset),str(len(body) if length is None else length)],input=q,capture_output=True,timeout=60)
                if p.returncode!=(0 if ok else 1):raise ValueError((p.returncode,p.stderr[:1000],body[:20].hex()))
                if ok:
                    assert p.stdout==output;queries+=len(items)
                else:rejected+=1
            call(wire);call(wire,4093);profiles+=1
            v=g.View(io.BytesIO(wire),len(wire));v.verify(items,**binding)
            for i in range(v.pages):modes.add(wire[v.header_size+v.offset(i)])
            for bad in (wire[:-1],wire+b'x',b'GHO2'+wire[4:],wire[:4]+b'\xff'+wire[5:],wire[:-1]+bytes([wire[-1]^1])):call(bad,ok=False,q=b'')
            call(wire,ok=False,q=b'',length=len(wire)+1)
            call(wire,ok=False,q=str(len(items)).encode())
            expected.write_bytes(bytes([original[0]^1])+original[1:]);call(wire,ok=False,q=b'')
            expected.write_bytes(original+bytes(16));call(wire,ok=False,q=b'')
            if items:
                expected.write_bytes(original[:-16]);call(wire,ok=False,q=b'')
                expected.write_bytes(original[:88]+bytes([original[88]^1])+original[89:]);call(wire,ok=False,q=b'')
            expected.write_bytes(original)
            if v.pages:
                bad=bytearray(wire);bad[v.header_size]=255;bad[-32:]=hashlib.sha256(bad[:-32]).digest();call(bytes(bad),ok=False,q=b'')
            if max(0,v.pages-1)*v.width%8:
                bad=bytearray(wire);bad[-33]|=128;bad[-32:]=hashlib.sha256(bad[:-32]).digest();call(bytes(bad),ok=False,q=b'')
            return call
        for counts in fixtures:
            for stride in g.STRIDES:
                binding=dict(total=sum(counts),blocks=len(counts),source_size=2**40+7,source_hash=bytes(32),record_hash=b'r'*32)
                items=list(points(counts,stride));out=io.BytesIO();g.write_index(out,items,stride=stride,**binding)
                exercise(out.getvalue(),items,binding)
        # Force every page mode, not only the encoder's winning modes.
        items=[g.ENTRY.pack(i,i*256) for i in range(256)];raw=b''.join(items)
        binding=dict(total=65536,blocks=256,source_size=2**40+7,source_hash=bytes(32),record_hash=b'r'*32)
        delta=b''.join(g.varint(0 if i==0 else 1)+g.varint(0 if i==0 else 256) for i in range(256))
        def frame(page):
            head=g.MAGIC+b'\0'+b''.join(g.varint(v) for v in (65536,256,binding['source_size'],len(page)))+binding['source_hash']+binding['record_hash']
            body=head+page;return body+hashlib.sha256(body).digest()
        for page in (b'\0'+raw,b'\1'+zlib.compress(raw),b'\2'+delta,b'\3'+zlib.compress(delta),b'\4'+g.AFFINE.pack(0,0,1,256),b'\5'+b''.join(g.varint(v) for v in (0,0,1,256))):
            exercise(frame(page),items,binding)
        # Valid outer framing and recomputed digest cannot rescue malformed pages.
        call=exercise(frame(b'\5'+b''.join(g.varint(v) for v in (0,0,1,256))),items,binding)
        for page in (b'\5\x80\0\0\1\x80\2',b'\5'+g.varint(g.LIMIT)+b'\0\1\0',b'\5\0\0\1\x80\2\0',b'\3'+zlib.compress(delta)+b'x',b'\2'+delta[:-1],b'\1'+zlib.compress(bytes(4097))):
            call(frame(page),ok=False,q=b'')
    assert modes==set(range(6))
    print(json.dumps(dict(profiles=profiles,ordinal_queries=queries,rejected_cases=rejected,modes=sorted(modes),verified=True)),flush=True)

if __name__=='__main__':run(Path(sys.argv[1]).resolve())
