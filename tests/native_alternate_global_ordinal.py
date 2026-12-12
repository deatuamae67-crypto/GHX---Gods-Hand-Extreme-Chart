"""Read every libdeflate GHO3 locator through the unchanged native reader."""
import hashlib
import io
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import compact_global_ordinal_research as g
from compact_global_ordinal_benchmark import points
from tuned_global_ordinal_benchmark import cases


def run(binary):
    profiles=queries=0
    with tempfile.TemporaryDirectory() as tmp:
        index=Path(tmp)/'index';expected=Path(tmp)/'expected'
        for name,counts in cases():
            for stride in g.STRIDES:
                binding=dict(total=sum(counts),blocks=len(counts),source_size=64+100*len(counts),
                             source_hash=hashlib.sha256(b'fixture prefix').digest(),record_hash=hashlib.sha256(b'fixture records').digest())
                items=list(points(counts,stride));out=io.BytesIO()
                g.write_index(out,iter(items),stride=stride,compression_search='libdeflate',**binding)
                wire=out.getvalue();raw=b''.join(items)
                expected.write_bytes(struct.pack('<QQQ32s32s',*(binding[k] for k in ('total','blocks','source_size','source_hash','record_hash')))+raw)
                query=(' '.join(map(str,range(len(items))))+'\n').encode()
                for offset in (0,4093):
                    index.write_bytes(b'x'*offset+wire+(b'end' if offset else b''))
                    p=subprocess.run([str(binary),str(index),str(expected),str(offset),str(len(wire))],input=query,capture_output=True,timeout=60)
                    if p.returncode or p.stdout!=raw:raise ValueError((p.returncode,p.stderr[:1000],name,stride,offset))
                    queries+=len(items)
                profiles+=1
    print(json.dumps(dict(profiles=profiles,ordinal_queries=queries,exact=True)),flush=True)

if __name__=='__main__':run(Path(sys.argv[1]).resolve())
