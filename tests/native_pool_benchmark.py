"""Verify persistent pool versus async-window control across multiple requests."""
import hashlib
import json
from pathlib import Path
import random
import subprocess
import sys
import time
import ghx
import ghx_prefix_resume as resume

def request(seed,n):
    rng=random.Random(seed);raw=bytearray()
    for i in range(n):
        note=ghx.encode_json([i*7,i%4,i%5,"repeat" if i%3 else rng.randbytes(32).hex()]).encode()
        raw.extend(ghx.RECORD.pack(i//500,len(note)));raw.extend(note)
    return resume.PIPE_REQUEST.pack(b"GXPC",len(raw),n)+raw

def run(binary):
    # Different request sizes, duplicates, partial final windows and multiple sections.
    counts=[1,700,1400,800]*6
    payload=b"".join(request(i,n) for i,n in enumerate(counts))
    baseline=None
    for workers,mode in ((1,"pool"),(4,"async"),(4,"pool")):
        args=[str(binary),"serve-prefix-chunks","--profile","fast","--indexed","--compact-blocks",
              "--adaptive-blocks","--workers",str(workers),"--block-size","4096"]
        if mode=="async":args.append("--async-windows")
        start=time.perf_counter();p=subprocess.run(args,input=payload,capture_output=True,check=True)
        seconds=time.perf_counter()-start
        assert p.stdout.startswith(resume.PIPE_MAGIC)
        pos=len(resume.PIPE_MAGIC);done=0;blocks=size=0
        while pos<len(p.stdout):
            tag=p.stdout[pos:pos+1];pos+=1
            if tag==b"F":
                row,frame=resume.PIPE_FRAME.unpack_from(p.stdout,pos);pos+=resume.PIPE_FRAME.size
                assert 0<row<=ghx.MAX_BLOCK and 32<frame<=ghx.MAX_BLOCK+52
                offset,bounds=ghx.decode_json(p.stdout[pos:pos+row]);assert offset==size and len(bounds)==3
                pos+=row+frame;blocks+=1;size+=frame
            elif tag==b"D":
                n,b,s=resume.PIPE_DONE.unpack_from(p.stdout,pos);pos+=resume.PIPE_DONE.size
                assert done<len(counts) and (n,b,s)==(counts[done],blocks,size)
                done+=1;blocks=size=0
            else:raise AssertionError("invalid response")
        assert done==len(counts) and pos==len(p.stdout)
        digest=hashlib.sha256(p.stdout).hexdigest()
        if baseline is None:baseline=digest
        assert digest==baseline
        print(json.dumps({"mode":mode,"workers":workers,"requests":done,"notes":sum(counts),
                          "seconds":seconds,"response_sha256":digest,"verified":True}),flush=True)
    # A bad second request must not be reported as successfully complete.
    p=subprocess.run([str(binary),"serve-prefix-chunks","--profile","fast","--workers","4"],
                     input=request(1,800)+resume.PIPE_REQUEST.pack(b"GXPC",20,2)+b"bad",capture_output=True)
    assert p.returncode!=0 and p.stdout.startswith(resume.PIPE_MAGIC)
if __name__=="__main__":run(Path(sys.argv[1]).resolve())
