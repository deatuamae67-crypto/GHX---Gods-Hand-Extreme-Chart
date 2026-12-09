"""Benchmark GHX and supported THR codecs on the same explicit synthetic notes."""
import argparse
from decimal import Decimal
import json
from pathlib import Path
import tempfile
from time import perf_counter
import random
import struct

import ghx
import ghx_thr as thr
import validate_ghx


def fixture(path,kind,n):
    rng=random.Random(921)
    with path.open("w",encoding="utf-8") as f:
        f.write('{"song":{"song":"benchmark","format":"psych_v1","keyCount":4,"bpm":120,"notes":[{"sectionNotes":[')
        for i in range(n):
            if i:f.write(",")
            if kind=="regular":note=[i*125,i%4,0]
            elif kind=="dense":note=[i//100,i%8,0]
            elif kind=="typed":note=[i*125,i%8,rng.randrange(4)*125,rng.choice(["Normal","Alt","Custom"])]
            elif kind=="ieee-exact":note=[Decimal.from_float(i*3+rng.random()*2),rng.randrange(8),
                                        Decimal.from_float(struct.unpack("<f",struct.pack("<f",rng.random()*100))[0])]
            else:note=[Decimal(i*8+rng.randrange(8))/8,rng.randrange(8),Decimal(rng.randrange(1000))/8]
            f.write(ghx.encode_json(note))
        f.write("]}]}}")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--notes",type=int,default=20000)
    args=p.parse_args()
    if not 1<=args.notes<=100000:p.error("notes must be 1..100000")
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        for kind in ("regular","dense","typed","irregular","ieee-exact"):
            src=root/(kind+".json")
            fixture(src,kind,args.notes)
            baseline=root/(kind+"-v12.ghx")
            start=perf_counter()
            ghx.pack(src,baseline,"v12-absolute")
            assert ghx.verify(baseline,src)==args.notes
            assert validate_ghx.validate(baseline)["actual_notes"]==args.notes
            print(json.dumps({"fixture":kind,"format":"GHX v0.12","notes":args.notes,
                              "bytes":baseline.stat().st_size,"seconds":perf_counter()-start,"verified":True}),flush=True)
            archive=root/(kind+".ghx")
            start=perf_counter()
            ghx.pack(src,archive,"absolute")
            elapsed=perf_counter()-start
            assert archive.stat().st_size<=baseline.stat().st_size
            assert ghx.verify(archive,src)==args.notes
            assert validate_ghx.validate(archive)["actual_notes"]==args.notes
            with ghx.Reader(archive) as reader:
                expected=list(reader.records())
                chart=reader.chart
            print(json.dumps({"fixture":kind,"format":"GHX absolute","notes":args.notes,
                              "bytes":archive.stat().st_size,"seconds":elapsed,"verified":True}),flush=True)
            methods=[("THR store",0),("THR deflate",8),("THR lzma",14)]
            if ghx.zstd is not None:methods.append(("THR zstd",93))
            for name,method in methods:
                dest=root/(kind+"-"+str(method)+".thr")
                start=perf_counter()
                assert thr.export_thr(archive,dest,method=method)==args.notes
                elapsed=perf_counter()-start
                with thr.ThrReader(dest) as reader:
                    assert list(reader.records())==expected
                    assert reader.chart==chart
                print(json.dumps({"fixture":kind,"format":name,"notes":args.notes,
                                  "bytes":dest.stat().st_size,"seconds":elapsed,"verified":True}),flush=True)


if __name__=="__main__":
    main()
