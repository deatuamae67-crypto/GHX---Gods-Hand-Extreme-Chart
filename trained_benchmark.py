"""Matched complete revision 4/5 archive sizes, including the trained bank."""
import argparse
import json
from pathlib import Path
import tempfile
from time import perf_counter
import ghx
import ghx_paged as paged
import train_models
import validate_paged
from preset_benchmark import fixture

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--notes",type=int,default=20000)
    p.add_argument("--profile",choices=ghx.PROFILES,default="fast")
    a=p.parse_args()
    if not 1<=a.notes<=100000:p.error("bounded benchmark")
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);src=root/"src.json"
        for kind in ("small-alphabet","typed","irregular"):
            fixture(src,kind,a.notes)
            for target in (1024,8192,1048576):
                old=root/f"{kind}-{target}-old.ghx";new=root/f"{kind}-{target}-new.ghx"
                paged.pack(src,old,a.profile,target,256,False,a.notes,False,True)
                start=perf_counter();report=train_models.train(old,new,a.notes);seconds=perf_counter()-start
                assert validate_paged.validate(old,a.notes)==validate_paged.validate(new,a.notes)
                assert report["bytes"]<=report["source_bytes"]
                print(json.dumps(dict(report,fixture=kind,profile=a.profile,block_target=target,
                                     train_seconds=seconds)),flush=True)
if __name__=="__main__":main()
