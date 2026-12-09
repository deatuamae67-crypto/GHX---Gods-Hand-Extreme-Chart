"""Compare measured seekable envelopes and GHX block targets, not estimates."""
import argparse
import hashlib
import json
from pathlib import Path
import tempfile
from time import perf_counter
import ghx
import ghx_paged as paged
import validate_paged
import redundancy_benchmark as benchmark
import redundancy_research as sequential
import seekable_research as seekable

def run(notes,targets,widths,kinds):
    with tempfile.TemporaryDirectory(prefix="ghx-seekable-") as tmp:
        root=Path(tmp)
        for kind in kinds:
            src=root/"chart.json";expected=benchmark.fixture(src,notes,kind);rows=[]
            for target in targets:
                base=root/"base.ghx";start=perf_counter()
                benchmark.pack_focused(src,base,target,notes)
                if validate_paged.validate(base,notes)["record_sha256"]!=expected:raise ValueError("baseline digest")
                rows.append(dict(mode="GHX",block_target=target,bytes=base.stat().st_size,seconds=perf_counter()-start))
                with paged.PagedReader(base) as original:
                    ids=sorted({0,original.block_count//2,original.block_count-1})
                    raw={i:list(original.block_records(i)) for i in ids}
                for width in widths:
                    a=root/"sequential";b=root/"seekable";restored=root/"restored.ghx"
                    result=sequential.pack(base,a,width)
                    rows.append(dict(mode="GXR0",block_target=target,chunk_width=width,bytes=result["bytes"]))
                    start=perf_counter();result=seekable.pack(base,b,width)
                    with seekable.ByteReader(b,base.stat().st_size) as stream:
                        with seekable.reader(stream) as inner:
                            for i in ids:
                                if list(inner.block_records(i))!=raw[i]:raise ValueError("selective note mismatch")
                            selective_chunks=stream.decoded_chunks;selective_bytes=stream.decoded_bytes
                            n=sum(1 for _ in inner.records(notes))
                            if n!=notes:raise ValueError("count mismatch")
                            if stream.verify()!=result["source_sha256"]:raise ValueError("whole-file mismatch")
                    seekable.restore(b,restored,base.stat().st_size)
                    if validate_paged.validate(restored,notes)["record_sha256"]!=expected:raise ValueError("independent restore mismatch")
                    rows.append(dict(mode="GXS0",block_target=target,chunk_width=width,bytes=result["bytes"],
                                     chunks=result["chunks"],selective_chunks_decoded=selective_chunks,
                                     selective_bytes_decoded=selective_bytes,seconds=perf_counter()-start))
                    a.unlink();b.unlink();restored.unlink()
                base.unlink()
            print(json.dumps({"kind":kind,"notes":notes,"record_sha256":expected,"results":rows,
                              "best":min(rows,key=lambda x:x["bytes"]),"verified":True}),flush=True)
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--notes",type=int,default=100000)
    p.add_argument("--block-targets",nargs="+",type=int,default=[65536,1048576,8388608])
    p.add_argument("--chunk-widths",nargs="+",type=int,default=[65536,1048576,8388608])
    p.add_argument("--cases",nargs="+",choices=benchmark.CASES,default=benchmark.CASES);a=p.parse_args()
    if not 1<=a.notes<=1000000 or any(not 1<=x<=ghx.MAX_BLOCK for x in a.block_targets) or any(x not in seekable.WIDTHS for x in a.chunk_widths):p.error("invalid research bounds")
    run(a.notes,a.block_targets,a.chunk_widths,a.cases)
if __name__=="__main__":main()
