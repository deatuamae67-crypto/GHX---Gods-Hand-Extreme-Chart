"""Whole-file synthetic tests of higher-order, lane-conditioned and adaptive prediction."""
import argparse
import json
import random
from pathlib import Path
import tempfile
import ghx
import ghx_paged as paged
import predictor_research as research

def fixture(path,n,mode):
    rng=random.Random(921)
    with path.open("w",encoding="utf-8") as out:
        out.write('{"song":{"notes":[{"sectionNotes":[')
        for i in range(n):
            lane=i%4
            if mode=="polynomial":t=4*i+i*i+2*i*i*i;d=i*i
            elif mode=="lane":t=(i//4)**3+lane*10000000;d=(i//4)**2+lane*10000
            elif mode=="switch":
                j=i%128;t=i*1000+(j*j*j if (i//128)%2 else j);d=j if (i//128)%2 else 1
            else:t=rng.randrange(10**9);d=rng.randrange(10000);lane=rng.randrange(4)
            if i:out.write(",")
            out.write(ghx.encode_json([t,lane,d,"kind"+str(lane)]))
        out.write("]}]}}")

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--notes",type=int,default=2000)
    p.add_argument("--profile",choices=ghx.PROFILES,default="balanced")
    p.add_argument("--block-target",type=int,default=8192);p.add_argument("--maximum",action="store_true")
    a=p.parse_args()
    if not 1<=a.notes<=100000:p.error("bounded synthetic benchmark")
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        for mode in ("polynomial","lane","switch","irregular"):
            src=root/(mode+".json");base=root/(mode+".ghx");fixture(src,a.notes,mode)
            paged.pack(src,base,a.profile,a.block_target,256,False,a.notes,False,True)
            result=research.evaluate(base,a.notes,a.maximum)
            print(json.dumps(dict(result,fixture=mode,profile=a.profile)),flush=True)
if __name__=="__main__":main()
