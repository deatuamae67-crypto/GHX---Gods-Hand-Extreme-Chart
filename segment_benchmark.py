"""Compare fixed/adaptive full archives, preserving identical records and metadata."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
from time import perf_counter
import random
import sys

import ghx
import ghx_paged
import validate_paged
import validate_ghx


def fixture(path,kind,n):
    rng=random.Random(277)
    with path.open("w",encoding="utf-8") as f:
        f.write('{"song":{"notes":[{"sectionNotes":[')
        for i in range(n):
            if i:f.write(",")
            if kind=="homogeneous" or i<n//2:
                note=[i*4,i%4,0,"regular"]
            else:
                note=[i*4+rng.randrange(4),rng.randrange(8),rng.randrange(2048),
                      "irregular-"+str(rng.randrange(100))]
            f.write(ghx.encode_json(note))
        f.write("]}]}}")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--native",type=Path);p.add_argument("--notes",type=int,default=20000)
    p.add_argument("--profile",choices=("fast","balanced","absolute"),default="balanced")
    a=p.parse_args()
    if not 1<=a.notes<=100000:p.error("bounded benchmark: 1..100000 notes")
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);src=root/"src.json"
        for kind in ("homogeneous","mixed"):
            fixture(src,kind,a.notes)
            for implementation in (["python","native"] if a.native else ["python"]):
                for paged in (False,True):
                    previous=None
                    for adaptive in (False,True):
                        dst=root/f"{kind}-{implementation}-{paged}-{adaptive}.ghx"
                        start=perf_counter()
                        if implementation=="python":
                            if paged:ghx_paged.pack(src,dst,a.profile,1<<20,256,True,a.notes,adaptive)
                            else:ghx.pack(src,dst,a.profile,1<<20,True,True,a.notes,adaptive)
                        else:
                            flags=["--profile",a.profile,"--indexed","--block-size","1048576","--max-notes",str(a.notes)]
                            flags+=["--page-rows","256"] if paged else ["--compressed-manifest"]
                            if adaptive:flags.append("--adaptive-blocks")
                            subprocess.run([str(a.native.resolve()),"pack",str(src),str(dst),*flags],
                                           check=True,capture_output=True,timeout=240)
                        seconds=perf_counter()-start
                        report=(validate_paged.validate if paged else validate_ghx.validate)(dst,a.notes)
                        assert report["actual_notes"]==a.notes
                        h=hashlib.sha256()
                        with (ghx_paged.PagedReader if paged else ghx.Reader)(dst) as r:
                            blocks=len(r.offsets)
                            for section,note in r.records(a.notes):
                                raw=ghx.encode_json(note).encode()
                                h.update(ghx.RECORD.pack(section,len(raw)));h.update(raw)
                        digest=h.hexdigest()
                        if previous is None:previous=digest
                        else:assert digest==previous
                        if not paged:assert ghx.verify(dst,src,limit=a.notes)==a.notes
                        print(json.dumps({"fixture":kind,"implementation":implementation,"paged":paged,
                            "adaptive":adaptive,"profile":a.profile,"notes":a.notes,"blocks":blocks,
                            "bytes":dst.stat().st_size,"seconds":round(seconds,6),
                            "record_sha256":digest,"verified":True}),flush=True)
if __name__=="__main__":main()
