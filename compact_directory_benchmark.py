"""Measure whole-file codec 24 gains without a new compression model."""
import argparse
import json
from pathlib import Path
import tempfile
import subprocess
from time import perf_counter
import ghx
import validate_ghx
from thr_benchmark import fixture

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--notes",type=int,default=2000)
    p.add_argument("--native",type=Path)
    a=p.parse_args()
    if not 1<=a.notes<=20000:p.error("bounded benchmark")
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);src=root/"src.json"
        for kind in ("regular","typed","irregular","ieee-exact"):
            fixture(src,kind,a.notes)
            for implementation in (["python","native"] if a.native else ["python"]):
                previous=None
                for profile in ("v23-absolute","absolute"):
                    dst=root/f"{kind}-{implementation}-{profile}.ghx"
                    start=perf_counter()
                    if implementation=="python":
                        ghx.pack(src,dst,profile,compressed_manifest=True,max_notes=a.notes)
                    else:
                        subprocess.run([str(a.native.resolve()),"pack",str(src),str(dst),
                             "--profile",profile,"--compressed-manifest","--max-notes",str(a.notes)],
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
