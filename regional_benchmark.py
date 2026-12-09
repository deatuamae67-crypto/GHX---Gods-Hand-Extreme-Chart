"""Compare single/multiple banks on explicit synthetic stationary/regime-shift charts."""
import argparse
import json
from pathlib import Path
import random
import tempfile
import ghx
import ghx_paged as paged
import regional_models as regional


def fixture(path,n,shift):
    rng=random.Random(277)
    with path.open("w",encoding="utf-8") as f:
        f.write('{"song":{"notes":[{"sectionNotes":[')
        for i in range(n):
            g=min(7,i*8//n) if shift else 0
            lane=rng.randrange(2)+g*2
            sustain=rng.randrange(16)+g*257
            note=[i*4+rng.randrange(4),lane,sustain,chr(65+g*3+rng.randrange(3))]
            if i:f.write(",")
            f.write(ghx.encode_json(note))
        f.write("]}]}}")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--notes",type=int,default=20000)
    p.add_argument("--profile",choices=ghx.PROFILES,default="fast")
    p.add_argument("--block-target",type=int,default=8192)
    a=p.parse_args()
    if not 1<=a.notes<=100000:p.error("bounded benchmark")
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        for shift in (False,True):
            src=root/"chart.json";fixture(src,a.notes,shift)
            base=root/f"base-{shift}.ghx"
            paged.pack(src,base,a.profile,a.block_target,256,False,a.notes,False,True)
            result=regional.evaluate(base,a.notes)
            print(json.dumps(dict(result,fixture="regime-shift" if shift else "stationary",
                                  profile=a.profile,block_target=a.block_target)),flush=True)

if __name__=="__main__":main()
