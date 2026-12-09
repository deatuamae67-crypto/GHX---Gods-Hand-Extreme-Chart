"""Measure static table savings and actual complete-file differences."""
import argparse
import json
from pathlib import Path
import random
import subprocess
import tempfile
from time import perf_counter
import ghx
import ghx_preset
import ghx_rans
import validate_ghx


def fixture(path,kind,n):
    rng=random.Random(277)
    with path.open("w",encoding="utf-8") as f:
        f.write('{"song":{"notes":[{"sectionNotes":[')
        for i in range(n):
            if i:f.write(",")
            if kind=="small-alphabet":
                note=[i*4+rng.randrange(4),rng.randrange(4),rng.randrange(8)]
            elif kind=="typed":
                note=[i*4,rng.randrange(8),rng.randrange(16),chr(65+rng.randrange(26))]
            else:note=[i*125+rng.randrange(125),rng.randrange(8),rng.randrange(65536)]
            f.write(ghx.encode_json(note))
        f.write("]}]}}")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--notes",type=int,default=800)
    parser.add_argument("--native",type=Path)
    a=parser.parse_args()
    if not 1<=a.notes<=20000:parser.error("bounded benchmark")
    rng=random.Random(277)
    for alphabet in (2,4,16,64,256):
        data=bytes(rng.randrange(alphabet) for _ in range(160))
        old=ghx_rans.encode(data);new=ghx_preset.best(data,len(old))
        if new is not None:assert ghx_preset.decode(new,len(data))==data
        print(json.dumps({"byte_alphabet":alphabet,"symbols":len(data),
                          "dynamic_rans_bytes":len(old),
                          "best_preset_or_dynamic_bytes":len(new or old),"verified":True}),flush=True)
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);src=root/"src.json"
        for kind in ("small-alphabet","typed","irregular"):
            fixture(src,kind,a.notes)
            for implementation in (["python","native"] if a.native else ["python"]):
                previous=None
                for profile in ("v26-absolute","absolute"):
                    dst=root/f"{kind}-{implementation}-{profile}.ghx";start=perf_counter()
                    if implementation=="python":
                        ghx.pack(src,dst,profile,8192,False,True,a.notes)
                    else:
                        subprocess.run([str(a.native.resolve()),"pack",str(src),str(dst),
                             "--profile",profile,"--block-size", "8192",
                             "--compressed-manifest","--max-notes",str(a.notes)],
                             check=True,capture_output=True,timeout=240)
                    elapsed=perf_counter()-start
                    assert ghx.verify(dst,src,limit=a.notes)==a.notes
                    assert validate_ghx.validate(dst,a.notes)["actual_notes"]==a.notes
                    size=dst.stat().st_size
                    if previous is None:previous=size
                    else:assert size<=previous
                    with ghx.Reader(dst) as r:
                        codecs=[]
                        for off in r.offsets:r.file.seek(off+4);codecs.append(r.file.read(1)[0])
                    print(json.dumps({"fixture":kind,"implementation":implementation,"profile":profile,
                           "notes":a.notes,"bytes":size,"reduction_percent":100*(1-size/previous),
                           "seconds":elapsed,"codecs":codecs,"verified":True}),flush=True)
if __name__=="__main__":main()
