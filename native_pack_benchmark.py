"""Measure native compression on a bounded synthetic fixture."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile
from time import perf_counter

from bench_synthetic import fixture
import ghx
import validate_ghx


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary",type=Path)
    parser.add_argument("--notes",type=int,default=20000)
    args=parser.parse_args()
    if not 1<=args.notes<=100000:
        parser.error("notes must be 1..100000")
    binary=str(args.binary.resolve())
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        for kind in ("regular","typed","irregular"):
            src=root/(kind+".json")
            fixture(src,kind,args.notes)
            for name,workers in (("python",0),("native-1",1),("native-3",3)):
                dst=root/(kind+"-"+name+".ghx")
                start=perf_counter()
                if workers:
                    subprocess.run([binary,"pack",str(src),str(dst),"--profile","absolute",
                                    "--workers",str(workers),"--block-size","262144"],
                                   check=True,capture_output=True,timeout=180)
                else:
                    ghx.pack(src,dst,"absolute",262144)
                elapsed=perf_counter()-start
                assert validate_ghx.validate(dst)["actual_notes"]==args.notes
                restored=root/"restored.json"
                ghx.unpack(dst,restored)
                assert ghx.DECODER.decode(src.read_text(encoding="utf-8"))==ghx.DECODER.decode(restored.read_text(encoding="utf-8"))
                print(json.dumps({"fixture":kind,"implementation":name,"notes":args.notes,
                                  "json_bytes":src.stat().st_size,"ghx_bytes":dst.stat().st_size,
                                  "seconds":round(elapsed,6),"verified":True}),flush=True)


if __name__=="__main__":
    main()
