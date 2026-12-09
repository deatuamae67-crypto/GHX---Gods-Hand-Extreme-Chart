"""Targeted benchmark: exact binary64 decimals mixed with ordinary decimals."""
from decimal import Decimal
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


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native",type=Path)
    a=parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);src=root/"source.json";rng=random.Random(921)
        # One region permits exact IEEE word coding; the other deliberately
        # requires ordinary exact decimal coding. Both are explicit records.
        notes1=[[Decimal.from_float(i*3+rng.random()),rng.randrange(8),0] for i in range(2400)]
        notes2=[[Decimal(i*3)+Decimal("0.1"),rng.randrange(8),0] for i in range(2400,4800)]
        src.write_text(ghx.encode_json({"song":{"notes":[{"sectionNotes":notes1},
                    {"sectionNotes":notes2}]}}),encoding="utf-8")
        for implementation in (["python","native"] if a.native else ["python"]):
            baseline=None
            for adaptive in (False,True):
                dst=root/f"{implementation}-{adaptive}.ghx";start=perf_counter()
                if implementation=="python":
                    ghx.pack(src,dst,"absolute",1<<20,True,True,4800,adaptive)
                else:
                    flags=["--profile","absolute","--indexed","--compressed-manifest"]
                    if adaptive:flags.append("--adaptive-blocks")
                    subprocess.run([str(a.native.resolve()),"pack",str(src),str(dst),*flags],
                                   check=True,capture_output=True,timeout=240)
                seconds=perf_counter()-start
                assert validate_ghx.validate(dst)["actual_notes"]==4800
                assert ghx.verify(dst,src,limit=4800)==4800
                with ghx.Reader(dst) as r:
                    codecs=[]
                    for offset in r.offsets:
                        r.file.seek(offset+4);codecs.append(r.file.read(1)[0])
                size=dst.stat().st_size
                if baseline is None:baseline=size
                print(json.dumps({"implementation":implementation,"adaptive":adaptive,
                      "notes":4800,"bytes":size,"reduction_percent":100*(1-size/baseline),
                      "codecs":codecs,"seconds":seconds,"verified":True}),flush=True)
if __name__=="__main__":main()
