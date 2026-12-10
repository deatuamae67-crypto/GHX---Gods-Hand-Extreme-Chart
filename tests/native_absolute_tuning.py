"""Verify native Absolute tuning against exact pre-v0.76 candidate baseline."""
import hashlib
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import time
import ghx
import validate_ghx
from native_conformance import archive

def run(binary,encoder,n):
    with tempfile.TemporaryDirectory(prefix="ghx-tuning-") as tmp:
        root=Path(tmp);raw_path=root/"raw";old=root/"old";new=root/"new";out=root/"chart.ghx"
        for kind in ("identical","stacks","mixed","irregular","periodic"):
            rng=random.Random(921);raw=bytearray()
            for i in range(n):
                if kind=="identical":note=b"[0,1,0]"
                elif kind=="stacks":note=("[%d,%d,0]"%(i//32*7,(i//8)%4)).encode()
                elif kind=="periodic":note=("[%d,%d,%d]"%(i*7,i%4,i%8)).encode()
                elif kind=="mixed":
                    note=('[%d,%d,%d,"%08x"]'%(i//4*7,(i//2)%4,(i//4)%17,(i*2654435761)&0xffffffff)).encode() if i%4==0 else ("[%d,%d,0]"%(i//4*7,(i//2)%4)).encode()
                else:note=("[%d,%d,%d]"%(rng.randrange(10**9),rng.randrange(8),rng.randrange(1000))).encode()
                raw.extend(ghx.RECORD.pack(0,len(note)));raw.extend(note)
            raw=bytes(raw);raw_path.write_bytes(raw);start=time.perf_counter()
            subprocess.run([str(encoder),"--absolute-compare",str(raw_path),str(old),str(new)],check=True,capture_output=True,timeout=300)
            before,after=old.read_bytes(),new.read_bytes()
            assert len(after)<=len(before)
            sizes=[]
            for payload in (before,after):
                codec=payload[0];data=payload[1:]
                assert ghx.decompress(codec,data,len(raw))==raw
                assert validate_ghx.decode(codec,data,len(raw))==raw
                out.write_bytes(archive([(codec,raw,data,n)]));sizes.append(out.stat().st_size)
                assert subprocess.run([str(binary),"records",str(out),"--max-notes",str(n)],check=True,capture_output=True).stdout==raw
                assert validate_ghx.validate(out,n)["actual_notes"]==n
            assert sizes[1]<=sizes[0]
            print(json.dumps({"fixture":kind,"notes":n,"baseline_codec":before[0],"tuned_codec":after[0],
                              "baseline_bytes":sizes[0],"tuned_bytes":sizes[1],
                              "saved_bytes":sizes[0]-sizes[1],"seconds_both":time.perf_counter()-start,
                              "record_sha256":hashlib.sha256(raw).hexdigest(),"verified":True}),flush=True)
if __name__=="__main__":run(Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve(),int(sys.argv[3]) if len(sys.argv)>3 else 4000)
