"""Sparse large residuals: compare complete GHX and supported THR archives."""
import argparse
from decimal import Decimal
import json
from pathlib import Path
import random
import subprocess
import tempfile
from time import perf_counter
import ghx
import ghx_thr
import ghx_ieee
import validate_ghx


def fixture(path,kind,n):
    rng=random.Random(477)
    with path.open("w",encoding="utf-8") as f:
        f.write('{"song":{"song":"benchmark","format":"psych_v1","keyCount":4,"bpm":120,"notes":[{"sectionNotes":[')
        for i in range(n):
            if i:f.write(",")
            if kind=="fixed-outliers":
                sustain=rng.randrange(16) if i%127 else 2**40+rng.randrange(65536)
                note=[i*4,i%8,sustain]
            elif kind=="ieee-outliers":
                word=0x3ff0000000000000|rng.randrange(256)
                if i%127==0:word=0x4010000000000000|rng.getrandbits(40)
                note=[i*4,i%8,Decimal(ghx_ieee.render(word,0).decode())]
            else:note=[i*4+rng.randrange(4),rng.randrange(8),rng.randrange(1024)]
            f.write(ghx.encode_json(note))
        f.write("]}]}}")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--notes",type=int,default=2000);p.add_argument("--native",type=Path)
    a=p.parse_args()
    if not 1<=a.notes<=20000:p.error("bounded benchmark: 1..20000 notes")
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);src=root/"src.json"
        for kind in ("fixed-outliers","ieee-outliers","irregular"):
            fixture(src,kind,a.notes)
            for implementation in (["python","native"] if a.native else ["python"]):
                previous=None
                for profile in ("v22-absolute","absolute"):
                    dst=root/f"{kind}-{implementation}-{profile}.ghx";start=perf_counter()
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
            archive=root/f"{kind}-python-absolute.ghx"
            with ghx.Reader(archive) as r:expected=list(r.records());chart=r.chart
            methods=[("deflate",8),("lzma",14)]
            if ghx.zstd is not None:methods.append(("zstd",93))
            for name,method in methods:
                dst=root/f"{kind}-{name}.thr"
                assert ghx_thr.export_thr(archive,dst,method=method,max_notes=a.notes)==a.notes
                with ghx_thr.ThrReader(dst) as r:assert list(r.records())==expected and r.chart==chart
                print(json.dumps({"fixture":kind,"implementation":"THR","profile":name,
                            "notes":a.notes,"bytes":dst.stat().st_size,"verified":True}),flush=True)

if __name__=="__main__":main()
