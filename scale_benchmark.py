"""Bounded standalone streaming regression; no expanded output chart is written."""
import argparse
import hashlib
import json
from pathlib import Path
import random
import struct
import subprocess
import tempfile
from time import perf_counter

import ghx
from ghx_edit import raw_block
import validate_ghx


def fixture(path,n):
    rng=random.Random(921)
    expected=hashlib.sha256()
    with path.open("wb") as out:
        out.write(b'{"song":{"keyCount":4,"notes":[')
        for i in range(n):
            section=i//512
            if i%512==0:
                if i:out.write(b']},')
                out.write(b'{"sectionBeats":4,"bpm":120,"sectionNotes":[')
            else:out.write(b",")
            # Deliberately nonconstant timestamps, lanes, and sustains.
            note=f'[{i*2+rng.randrange(2)},{rng.randrange(8)},{rng.randrange(1024)}]'.encode()
            out.write(note)
            expected.update(struct.pack("<II",section,len(note)))
            expected.update(note)
        if n:out.write(b"]}")
        out.write(b"]}}")
    return expected.hexdigest()


def decoded_digest(path,n):
    h=hashlib.sha256()
    with ghx.Reader(path) as r:
        for i in range(len(r.offsets)):
            h.update(raw_block(r,i,validate_ghx.decode)[1])
    assert validate_ghx.validate(path,max_notes=n)["actual_notes"]==n
    return h.hexdigest()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--notes",type=int,default=100000)
    p.add_argument("--native",type=Path)
    p.add_argument("--block-size",type=int,default=262144)
    a=p.parse_args()
    if not 1<=a.notes<=250000:p.error("bounded benchmark supports 1..250000 notes")
    if not 4096<=a.block_size<=ghx.MAX_BLOCK:p.error("invalid benchmark block target")
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);src=root/"source.json"
        expected=fixture(src,a.notes)
        modes=["python"]+(["native"] if a.native else [])
        for mode in modes:
            dst=root/(mode+".ghx");start=perf_counter()
            if mode=="python":
                assert ghx.pack(src,dst,"fast",a.block_size,True,True,a.notes)==a.notes
            else:
                binary=str(a.native.resolve())
                report=subprocess.run([binary,"pack",str(src),str(dst),"--profile","fast",
                    "--indexed","--compressed-manifest","--block-size",str(a.block_size),
                    "--max-notes",str(a.notes),"--workers","2"],
                    check=True,capture_output=True,timeout=180)
                assert json.loads(report.stdout)["actual_notes"]==a.notes
            pack_seconds=perf_counter()-start
            start=perf_counter()
            assert decoded_digest(dst,a.notes)==expected
            assert ghx.verify(dst,src,limit=a.notes)==a.notes
            verification_seconds=perf_counter()-start
            if a.native:
                result=subprocess.run([str(a.native.resolve()),"validate",str(dst),
                    "--max-notes",str(a.notes)],capture_output=True,check=True,timeout=180)
                assert json.loads(result.stdout)["actual_notes"]==a.notes
            with ghx.Reader(dst) as r:
                blocks=len(r.offsets);compressed=r.compressed_manifest
            print(json.dumps({"implementation":mode,"notes":a.notes,"blocks":blocks,
                "source_bytes":src.stat().st_size,"archive_bytes":dst.stat().st_size,
                "compressed_manifest":compressed,"record_sha256":expected,
                "pack_seconds":round(pack_seconds,6),
                "verification_seconds":round(verification_seconds,6),"verified":True}),flush=True)
    # Peak RSS here is for the harness itself, not individual phases or children.
    try:
        import resource
        import sys
        peak=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        print(json.dumps({"harness_peak_rss_bytes":peak if sys.platform=="darwin" else peak*1024,
                          "scope":"entire Python harness; excludes child processes"}))
    except ImportError:
        print(json.dumps({"harness_peak_rss_bytes":None,"scope":"unavailable on this platform"}))


if __name__=="__main__":
    main()
