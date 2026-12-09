"""Compare exactly identical stored note payloads, with full archive sizes."""
import argparse
import json
from pathlib import Path
import tempfile
import ghx_paged as paged
import validate_paged
from thr_benchmark import fixture

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--notes",type=int,default=20000)
    a=p.parse_args()
    if not 1<=a.notes<=100000:p.error("bounded benchmark")
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);src=root/"src.json"
        for kind in ("regular","irregular"):
            fixture(src,kind,a.notes)
            for target in (256,4096,1048576):
                a3=root/f"{kind}-{target}-3.ghx";a4=root/f"{kind}-{target}-4.ghx"
                paged.pack(src,a3,"fast",target,256,True,a.notes)
                paged.reframe(a3,a4,max_notes=a.notes)
                old=validate_paged.validate(a3,a.notes);new=validate_paged.validate(a4,a.notes)
                assert old==new
                with paged.PagedReader(a3) as r,paged.PagedReader(a4) as q:
                    assert all(r.block_payload(i)==q.block_payload(i) for i in range(r.block_count))
                    gain=r.end-q.end
                n,m=a3.stat().st_size,a4.stat().st_size
                print(json.dumps({"fixture":kind,"notes":a.notes,"block_target":target,
                    "blocks":old["blocks"],"revision3":n,"revision4":m,"physical_bytes_saved":gain,
                    "reduction_percent":100*(1-m/n),"verified":True}),flush=True)
if __name__=="__main__":main()
