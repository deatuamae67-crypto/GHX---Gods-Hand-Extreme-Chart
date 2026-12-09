"""Compare prior Absolute and higher-order context search on explicit records."""
import argparse
import hashlib
import json
from pathlib import Path
import random
import subprocess
import tempfile
from time import perf_counter

import ghx
import validate_ghx


def fixture(path,kind,count):
    rng=random.Random(71)
    history=[0,1,0,1,1]
    with path.open("w",encoding="utf-8") as f:
        f.write('{"song":{"notes":[{"sectionNotes":[')
        for i in range(count):
            if i:f.write(",")
            if kind=="context":
                # Stochastic higher-order dependencies, without procedural
                # instructions in the stored chart.
                bit=history[-5] ^ int(rng.random()<0.08)
                history.append(bit)
                note=[i*4,bit,0,"typed"]
            elif kind=="mixed":
                note=[i*4+rng.randrange(4),rng.randrange(8),rng.randrange(32),
                      "type-"+str(rng.randrange(12))]
            else:note=[i*4,i%4,0,"regular"]
            f.write(ghx.encode_json(note))
        f.write("]}]}}")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--notes",type=int,default=3000);p.add_argument("--native",type=Path)
    a=p.parse_args()
    if not 1<=a.notes<=20000:p.error("bounded benchmark: 1..20000 notes")
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);src=root/"src.json"
        for kind in ("context","mixed","regular"):
            fixture(src,kind,a.notes)
            for mode in (["python","native"] if a.native else ["python"]):
                previous=None
                for profile in ("v20-absolute","absolute"):
                    dst=root/f"{kind}-{mode}-{profile}.ghx";start=perf_counter()
                    if mode=="python":
                        ghx.pack(src,dst,profile,indexed=True,compressed_manifest=True,max_notes=a.notes)
                    else:
                        subprocess.run([str(a.native.resolve()),"pack",str(src),str(dst),
                            "--profile",profile,"--indexed","--compressed-manifest",
                            "--max-notes",str(a.notes)],check=True,capture_output=True,timeout=240)
                    seconds=perf_counter()-start
                    assert validate_ghx.validate(dst)["actual_notes"]==a.notes
                    assert ghx.verify(dst,src,limit=a.notes)==a.notes
                    codecs=[]
                    with ghx.Reader(dst) as r:
                        for off in r.offsets:r.file.seek(off+4);codecs.append(r.file.read(1)[0])
                    size=dst.stat().st_size
                    if previous is None:previous=size
                    print(json.dumps({"fixture":kind,"implementation":mode,"profile":profile,
                        "notes":a.notes,"bytes":size,"reduction_percent":100*(1-size/previous),
                        "seconds":round(seconds,6),"codecs":codecs,"verified":True}),flush=True)
if __name__=="__main__":main()
