"""Bounded synthetic comparison: lane-conditioned records and manifest storage."""
import argparse
import json
from pathlib import Path
import random
import tempfile
from time import perf_counter

import ghx
import validate_ghx


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--notes",type=int,default=5000)
    args=parser.parse_args()
    if not 1<=args.notes<=100000:parser.error("notes must be 1..100000")
    rng=random.Random(921)
    clocks=[0]*8
    sections=[]
    for i in range(args.notes):
        if i%128==0:
            sections.append({"sectionNotes":[],"mustHitSection":True,"sectionBeats":4,
                             "bpm":120,"altAnim":False,"changeBPM":False})
        lane=rng.randrange(8)
        clocks[lane]+=lane*13+1
        sections[-1]["sectionNotes"].append([clocks[lane],lane,lane*125,"lane-"+str(lane)])
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);src=root/"chart.json"
        src.write_text(ghx.encode_json({"song":{"song":"cross-field synthetic",
            "bpm":120,"keyCount":4,"notes":sections}}),encoding="utf-8")
        paths={}
        for profile in ("v14-absolute","absolute"):
            path=root/(profile+".ghx");start=perf_counter()
            count=ghx.pack(src,path,profile,indexed=True)
            elapsed=perf_counter()-start
            assert count==args.notes
            assert ghx.verify(path,src)==count
            assert validate_ghx.validate(path)["actual_notes"]==count
            with ghx.Reader(path) as reader:
                ids=[]
                for off in reader.offsets:
                    reader.file.seek(off+4);ids.append(reader.file.read(1)[0])
                manifest_bytes=path.stat().st_size-reader.end-ghx.FOOTER.size
            paths[profile]=path
            print(json.dumps({"fixture":"lane-conditioned synthetic","profile":profile,
                  "notes":count,"bytes":path.stat().st_size,"manifest_bytes":manifest_bytes,
                  "codecs":ids,"seconds":elapsed,"verified":True}),flush=True)
        assert paths["absolute"].stat().st_size<=paths["v14-absolute"].stat().st_size
        dest=root/"compact.ghx"
        report=ghx.repack_manifest(paths["absolute"],dest)
        assert ghx.verify(dest,src)==args.notes
        print(json.dumps(dict(report,fixture="lane-conditioned synthetic",
                             profile="absolute+compressed-manifest",bytes=dest.stat().st_size,
                             notes=args.notes)),flush=True)


if __name__=="__main__":
    main()
