"""Native reader rejects corrupted repeated physical frames after a cache hit."""
from pathlib import Path
import subprocess
import sys
import tempfile
import ghx
import ghx_paged as paged
import redundancy_benchmark as fixture

def run(binary):
    with tempfile.TemporaryDirectory(prefix="ghx-decode-cache-") as tmp:
        root=Path(tmp);src=root/"chart.json";fixture.fixture(src,400,"identical")
        for rev in (1,2,3,4,6):
            path=root/f"{rev}.ghx"
            if rev<3:ghx.pack(src,path,"fast",240,rev==2,False,400)
            else:paged.pack(src,path,"fast",240,4,True,400,False,rev>=4,1 if rev==6 else None)
            reader=ghx.Reader if rev<3 else paged.PagedReader
            with reader(path) as r:
                assert r.block_payload(0)==r.block_payload(1)
                offset=r.offsets[1]+(20 if rev<4 else 4)
            subprocess.run([str(binary),"validate",str(path),"--max-notes","400"],check=True,capture_output=True)
            data=bytearray(path.read_bytes());data[offset]^=1;bad=root/"bad.ghx";bad.write_bytes(data)
            result=subprocess.run([str(binary),"validate",str(bad),"--max-notes","400"],capture_output=True)
            if result.returncode==0:raise ValueError("native cache accepted a bad checksum")
            bad.unlink()
    print("native decoded cache corruption checks passed",flush=True)
if __name__=="__main__":run(Path(sys.argv[1]).resolve())
