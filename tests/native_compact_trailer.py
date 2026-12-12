"""Python/native parity for compact trailer framing, not chart authentication."""
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import compact_ordinal_trailer_research as t
from compact_global_ordinal_research import LIMIT
from test_compact_ordinal_trailer import VirtualTail


def run(binary):
    good=bad=0; rng=random.Random(921)
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/'wire'
        def call(mode,size,expected=None):
            nonlocal good,bad
            result=subprocess.run([str(binary),mode,str(path),str(size)],capture_output=True,timeout=10)
            if expected is None:
                assert result.returncode==1 and not result.stdout,(result.returncode,result.stdout,result.stderr)
                bad+=1
            else:
                assert result.returncode==0,(result.returncode,result.stderr)
                assert tuple(map(int,result.stdout.split()))==(expected.prefix,expected.index,expected.trailer)
                good+=1
        indexes=[105,127,128,255,256,16383,16384,(1<<21)-1,1<<21,(1<<32)-1,1<<32,(1<<56)-1,1<<56,(1<<63)-1,1<<63,LIMIT-100]
        indexes += [rng.randrange(105,LIMIT-100) for _ in range(100)]
        for index in indexes:
            wire=t.encode(index);size=60+index+len(wire)
            tail=wire.rjust(14,b'X');path.write_bytes(tail)
            expected=t.read_extent(VirtualTail(size,tail),size)
            call('tail',size,expected)
            path.write_bytes(tail[:-1]+b'X');call('tail',size)
        for wire in (b'\0GHX7',b'\0\xe9GHX7',b'\xff'*10+b'GHX7',b'\x02'+b'\x80'*9+b'GHX7',t.encode(999)):
            path.write_bytes(wire.rjust(14,b'X'));call('tail',200)
        for prefix,index in ((60,105),(4093,160),(8192,16384),*((((1<<32)+4093,160),) if os.name=='posix' else ())):
            wire=t.encode(index);size=prefix+index+len(wire)
            with path.open('wb') as f:f.seek(prefix+index);f.write(wire)
            with path.open('rb') as f:expected=t.read_extent(f,size)
            call('file',size,expected);call('file',size-1);call('file',size+1)
    print(json.dumps(dict(valid=good,rejected=bad,verified=True)),flush=True)

if __name__=='__main__':run(Path(sys.argv[1]).resolve())
