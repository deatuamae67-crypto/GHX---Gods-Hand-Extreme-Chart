"""Whole-file comparison including THR for identical supported explicit records."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile
from time import perf_counter
import ghx
import ghx_thr
import ghx_lzma
import validate_ghx
from thr_benchmark import fixture


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--notes",type=int,default=2000)
    p.add_argument("--native",type=Path)
    a=p.parse_args()
    if not 1<=a.notes<=20000:p.error("bounded benchmark: 1..20000 notes")
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);src=root/"src.json"
        for kind in ("regular","dense","typed","irregular","ieee-exact"):
            fixture(src,kind,a.notes)
            for implementation in (["python","native"] if a.native else ["python"]):
                previous=None
                for profile in ("v21-absolute","absolute"):
                    dst=root/f"{kind}-{implementation}-{profile}.ghx"
                    start=perf_counter()
                    # Both THR and GHX retain the same chart information;
                    # optional GHX temporal index is disabled for this comparison.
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
                with ghx_thr.ThrReader(dst) as r:
                    assert list(r.records())==expected and r.chart==chart
                print(json.dumps({"fixture":kind,"implementation":"THR","profile":name,
                                  "notes":a.notes,"bytes":dst.stat().st_size,"verified":True}),flush=True)


if __name__=="__main__":main()
