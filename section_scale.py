"""Compare section paging and root materialization in isolated processes."""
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


def rss():
    # On Linux ru_maxrss may include the pre-exec parent's historical
    # peak. VmHWM describes the current process address space instead.
    if sys.platform.startswith("linux"):
        try:
            for line in Path("/proc/self/status").read_text().splitlines():
                if line.startswith("VmHWM:"):return int(line.split()[1])*1024
        except (OSError,ValueError,IndexError):return None
        return None
    try:
        import resource
        value=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return value if sys.platform=="darwin" else value*1024
    except ImportError:return None

def fixture(path,n):
    h=hashlib.sha256()
    with path.open("wb") as f:
        f.write(b'{"song":{"notes":[')
        for i in range(n):
            section={"bpm":120,"index":i,"marker":f"section-{i:08d}",
                     "extras":{"tag":"metadata","values":[i,i+1,i+2]}}
            if i%17==0:section["sectionNotes"]=[[i,0,0]]
            else:section["sectionNotes"]=[]
            raw=ghx.encode_json(section).encode()
            if i:f.write(b",")
            f.write(raw)
            section["sectionNotes"]=[]
            raw=ghx.encode_json(section).encode()
            h.update(len(raw).to_bytes(8,"little"));h.update(raw)
        f.write(b"]}}")
    return h.hexdigest()

def worker(mode,source,dest,rows):
    start=perf_counter()
    if mode=="pack":
        n=paged.pack(source,dest,"fast",compact_blocks=True,section_rows=rows or None)
        report={"notes":n,"bytes":dest.stat().st_size,"revision":6 if rows else 4}
    else:
        with paged.PagedReader(source) as r:
            opened=perf_counter()-start;open_peak=rss()
            h=hashlib.sha256()
            for s in r.sections:
                raw=ghx.encode_json(s).encode();h.update(len(raw).to_bytes(8,"little"));h.update(raw)
            report={"revision":r.revision,"sections":len(r.sections),"open_seconds":opened,
                    "open_peak_rss_bytes":open_peak,"section_sha256":h.hexdigest()}
    report.update(seconds=perf_counter()-start,peak_rss_bytes=rss(),scope="Linux VmHWM after exec; other Unix ru_maxrss; Windows unavailable",operation=mode)
    print(json.dumps(report),flush=True)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--sections",type=int,default=100000)
    p.add_argument("--section-rows",type=int,default=128)
    p.add_argument("--worker",choices=("pack","read"));p.add_argument("--source",type=Path);p.add_argument("--dest",type=Path)
    a=p.parse_args()
    if a.worker:worker(a.worker,a.source,a.dest,a.section_rows);return
    if not 1<=a.sections<=1000000 or not 1<=a.section_rows<=4096:p.error("invalid benchmark limits")
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);src=root/"chart.json";expected=fixture(src,a.sections)
        reports=[]
        for rows in (0,a.section_rows):
            path=root/f"{rows}.ghx"
            for mode in ("pack","read"):
                report=json.loads(subprocess.run([sys.executable,str(Path(__file__).resolve()),"--worker",mode,
                    "--source",str(src if mode=="pack" else path),"--dest",str(path),"--section-rows",str(rows)],
                    check=True,capture_output=True).stdout)
                if mode=="read":assert report["section_sha256"]==expected and report["sections"]==a.sections
                print(json.dumps(dict(report,source_bytes=src.stat().st_size,section_rows=rows,
                    fixture_sections=a.sections)),flush=True)
            reports.append(validate_paged.validate(path))
        assert reports[0]["record_sha256"]==reports[1]["record_sha256"]
        assert reports[0]["actual_notes"]==reports[1]["actual_notes"]==(a.sections+16)//17
        print(json.dumps({"verified":True,"sections":a.sections,"notes":reports[0]["actual_notes"],
                          "record_sha256":reports[0]["record_sha256"],"section_sha256":expected}),flush=True)
if __name__=="__main__":main()
