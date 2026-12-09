"""Bounded synthetic full-file structural cost benchmark."""
import argparse
import json
from pathlib import Path
import random
import tempfile
import ghx
import ghx_paged as paged
import overhead_research as research
import train_models

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--notes",type=int,default=16000)
    p.add_argument("--block-target",type=int,default=256);p.add_argument("--page-rows",type=int,default=2)
    a=p.parse_args()
    if not 1<=a.notes<=100000:p.error("bounded synthetic benchmark")
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);src=root/"chart.json";rng=random.Random(921)
        chart={"song":{"notes":[{"sectionNotes":[[i*4,i%4,rng.randrange(32),"type"+str(i%3)] for i in range(a.notes)]}]}}
        src.write_text(ghx.encode_json(chart),encoding="utf-8")
        for sections in (None,1):
            base=root/f"base-{sections}.ghx";trained=root/f"trained-{sections}.ghx"
            paged.pack(src,base,"fast",a.block_target,a.page_rows,True,a.notes,False,True,sections)
            train_models.train(base,trained,a.notes,force=True)
            for path in (base,trained):
                print(json.dumps(research.evaluate(path,a.notes)),flush=True)
if __name__=="__main__":main()
