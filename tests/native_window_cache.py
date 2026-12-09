"""Exact output equivalence of native cache enabled/disabled, workers 1/4."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from time import perf_counter
import ghx
import validate_ghx
import validate_paged
import redundancy_benchmark as fixture

def run(binary):
    with tempfile.TemporaryDirectory(prefix="ghx-native-cache-") as tmp:
        root=Path(tmp);src=root/"source.json";expected=fixture.fixture(src,8192,"identical")
        for layout,opts in (("flat",[]),("paged",["--page-rows","4","--compact-blocks"]),("section",["--page-rows","4","--compact-blocks","--section-rows","1"])):
            for adaptive in (False,True):
                reference=None
                for workers in (1,4):
                    times={}
                    for enabled in (False,True):
                        dest=root/"chart.ghx";start=perf_counter()
                        cmd=[str(binary),"pack",str(src),str(dest),"--profile","balanced","--block-size","1024",
                             "--workers",str(workers),"--max-notes","8192","--indexed",*opts]
                        if adaptive:cmd.append("--adaptive-blocks")
                        if not enabled:cmd.append("--no-block-cache")
                        subprocess.run(cmd,check=True,capture_output=True)
                        times["cached_seconds" if enabled else "uncached_seconds"]=perf_counter()-start
                        raw=dest.read_bytes()
                        if reference is None:reference=raw
                        if raw!=reference:raise ValueError("cache changed bytes or worker ordering")
                        report=(validate_ghx if layout=="flat" else validate_paged).validate(dest,8192)
                        if report["actual_notes"]!=8192 or report["record_sha256"]!=expected:raise ValueError("record mismatch")
                        dest.unlink()
                    print(json.dumps(dict(times,layout=layout,adaptive=adaptive,workers=workers,bytes=len(reference),verified=True)),flush=True)
        # Exact byte comparisons must miss on an altered record or section.
        src.write_text('{"song":{"notes":[{"sectionNotes":['+','.join(['[0,1,0]']*128+['[0,2,0]']+['[0,1,0]']*128)+']},{"sectionNotes":['+','.join(['[0,1,0]']*256)+']}]}}')
        a=root/"a";b=root/"b";cmd=[str(binary),"pack",str(src)]
        for dest,extra in ((a,[]),(b,["--no-block-cache"])):
            subprocess.run(cmd+[str(dest),"--profile","fast","--block-size","240","--workers","4","--indexed",*extra],check=True,capture_output=True)
        if a.read_bytes()!=b.read_bytes():raise ValueError("nonidentical windows changed output")
if __name__=="__main__":run(Path(sys.argv[1]).resolve())
