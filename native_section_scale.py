"""Compare native flat/section-paged writer memory and exact record output."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from time import perf_counter

import ghx
import ghx_paged as paged
import validate_paged
from section_scale import fixture

def run(binary,src,dst,rows,n):
    args=[str(binary),"pack",str(src),str(dst),"--profile","fast",
          "--compact-blocks","--page-rows","256","--max-notes",str(n)]
    if rows:args+=["--section-rows",str(rows)]
    peak=None
    with tempfile.TemporaryDirectory() as tmp:
        measurement=Path(tmp)/"rss"
        # GNU time reports the native child's maximum RSS, not Python's.
        timed=sys.platform.startswith("linux") and Path("/usr/bin/time").is_file()
        if timed:args=["/usr/bin/time","-f","%M","-o",str(measurement),*args]
        start=perf_counter()
        result=subprocess.run(args,check=True,capture_output=True,timeout=600)
        elapsed=perf_counter()-start
        if timed:peak=int(measurement.read_text().strip())*1024
    report=json.loads(result.stdout)
    assert report["actual_notes"]==(n+16)//17
    verified=validate_paged.validate(dst,n)
    h=hashlib.sha256()
    with paged.PagedReader(dst) as reader:
        assert reader.revision==(6 if rows else 4)
        assert len(reader.sections)==n
        for section in reader.sections:
            data=ghx.encode_json(section).encode()
            h.update(len(data).to_bytes(8,"little"));h.update(data)
    # Stream native records independently; no expanded file or note list.
    record_digest=hashlib.sha256()
    with tempfile.TemporaryFile() as err:
        with subprocess.Popen([str(binary),"records",str(dst),"--max-notes",str(n)],
                              stdout=subprocess.PIPE,stderr=err) as proc:
            for chunk in iter(lambda:proc.stdout.read(1<<20),b""):record_digest.update(chunk)
            if proc.wait():
                err.seek(0)
                raise ValueError(err.read(8192).decode(errors="replace"))
    assert record_digest.hexdigest()==verified["record_sha256"]
    return {"revision":6 if rows else 4,"sections":n,"notes":report["actual_notes"],
            "bytes":dst.stat().st_size,"pack_seconds":elapsed,
            "native_peak_rss_bytes":peak,"section_rows":rows,"section_sha256":h.hexdigest(),
            "record_sha256":verified["record_sha256"],"verified":True}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--native",type=Path,required=True)
    p.add_argument("--sections",type=int,default=100000)
    p.add_argument("--section-rows",type=int,default=128)
    a=p.parse_args()
    if not 1<=a.sections<=1000000 or not 1<=a.section_rows<=4096:p.error("invalid limits")
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);src=root/"chart.json";expected=fixture(src,a.sections)
        before=None
        for rows in (0,a.section_rows):
            dst=root/f"chart-{rows}.ghx"
            report=run(a.native.resolve(),src,dst,rows,a.sections)
            assert report["section_sha256"]==expected
            if before is None:before=report["record_sha256"]
            else:assert report["record_sha256"]==before
            print(json.dumps(report),flush=True)

if __name__=="__main__":main()
