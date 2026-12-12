"""Check every native ordinal for strict-profile source fixtures."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import compact_explicit_header_research as h
import compact_explicit_dictionary_research as d
from test_explicit_id_profile import fixture


def run(binary):
    with tempfile.TemporaryDirectory() as tmp:
        payload=Path(tmp)/'payload'; digest=Path(tmp)/'digest'
        for k,kind in ((1,'cycle'),(2,'cycle'),(17,'rare')):
            raw,ids,_=fixture(100000,k,kind); n=len(ids)
            wire,_=h.candidates(raw,(65536,))[0]
            digest.write_bytes(hashlib.sha256(raw).digest())
            query=(' '.join(map(str,range(n)))+'\n').encode()
            for mapped in (False,True):
                offset=4093;payload.write_bytes(b'x'*offset+wire+b'end' if mapped else wire)
                args=[str(binary),str(payload),str(len(raw)),str(digest)]
                if mapped:args.extend([str(offset),str(len(wire))])
                p=subprocess.run(args,input=query,capture_output=True,timeout=60)
                if p.returncode or p.stdout!=raw:raise ValueError((p.returncode,p.stderr[:1000]))
            print(json.dumps(dict(k=k,fixture=kind,notes=n,payload_bytes=len(wire),queries=2*n,exact=True)),flush=True)
        raw,_,_=fixture(513,1,'cycle'); wire,_=h.candidates(raw,(1024,))[0]
        v=h.View(wire,len(raw)); fields,_=v.read_header(wire)
        _,_,mode,k,rows,stride,dr,dn,sn=fields
        head=h.MAGIC+bytes((mode,h.STRIDES.index(stride)))+b''.join(d.varint(i) for i in (k,rows,dr,dn,2))
        bad=head+wire[v.header_size:v.header_size+dn]+b'\0\0'
        payload.write_bytes(bad);digest.write_bytes(hashlib.sha256(raw).digest())
        p=subprocess.run([str(binary),str(payload),str(len(raw)),str(digest)],input=b'0\n',capture_output=True,timeout=60)
        if p.returncode!=1 or p.stdout:raise ValueError('native accepted incomplete explicit IDs')
        print(json.dumps(dict(count_only_reframed_rejected=True)),flush=True)

if __name__=='__main__':run(Path(sys.argv[1]).resolve())
