"""Measure actual explicit-note GHX archives and research byte envelopes."""
import argparse
import hashlib
import json
from pathlib import Path
import random
import tempfile
from time import perf_counter
import ghx
import ghx_lzma
import ghx_columns
import ghx_paged as paged
import ghx_grouped as grouped
import validate_paged
import redundancy_research as envelope

CASES=("identical","stacks","periodic","irregular")

def fixture(path,n,kind):
    rng=random.Random(921);h=hashlib.sha256()
    with path.open("wb") as out:
        out.write(b'{"song":{"notes":[{"sectionNotes":[')
        for i in range(n):
            if kind=="identical":note=b'[0,1,0,"Normal"]'
            elif kind=="stacks":note=b'[%d,%d,0,"Normal"]'%(i//2048*10,(i//512)%4)
            elif kind=="periodic":note=b'[%d,%d,%d,"Normal"]'%(i//128*256+(i%128)*2,i%4,i%8)
            else:note=b'[%d,%d,%d,"Normal"]'%(i*2+rng.randrange(2),rng.randrange(8),rng.randrange(1024))
            if i:out.write(b",")
            out.write(note);h.update(ghx.RECORD.pack(0,len(note)));h.update(note)
        out.write(b']}]}}')
    return h.hexdigest()

def focused(raw):
    candidates=[ghx.compress(raw,"fast"),(21,b"\0"+ghx_lzma.encode(raw,6))]
    if ghx.zstd is not None:
        packed=ghx.zstd.ZstdCompressor(level=19,write_checksum=True).compress(raw)
        if ghx.zstd.get_frame_parameters(packed).window_size<=ghx.MAX_BLOCK:candidates.append((7,packed))
    try:
        filtered=ghx_columns.transform(raw)
        if len(filtered)<=ghx.MAX_BLOCK:
            candidates.append((21,b"\1"+len(filtered).to_bytes(4,"little")+ghx_lzma.encode(filtered,6)))
    except ValueError:pass
    chosen=min(candidates,key=lambda x:(len(x[1]),x[0]))
    if ghx.decompress(chosen[0],chosen[1],len(raw))!=raw:raise ValueError("focused codec mismatch")
    return chosen

def pack_focused(source,dest,target,n):
    raw=bytearray();rows=total=0;counts={}
    with source.open(encoding="utf-8") as src,dest.open("wb") as out,tempfile.TemporaryFile() as pages,tempfile.TemporaryFile() as entries:
        spool=paged.PageSpool(pages,entries,16,False,True)
        out.write(ghx.HEADER.pack(b"GHX1",8))
        def flush():
            nonlocal rows
            if not rows:return
            codec,payload=focused(bytes(raw))
            counts[codec]=counts.get(codec,0)+1
            spool.append(out.tell(),None)
            paged.write_block(out,codec,rows,len(raw),ghx.digest(raw),payload,True)
            rows=0;raw.clear()
        def emit(section,note):
            nonlocal rows,total
            if total>=n:raise ValueError("note budget exceeded")
            data=ghx.encode_json(note).encode("utf-8")
            if raw and len(raw)+8+len(data)>target:flush()
            raw.extend(ghx.RECORD.pack(section,len(data)));raw.extend(data);rows+=1;total+=1
        chart=ghx.parse_chart(src,emit);flush()
        if total!=n:raise ValueError("focused count mismatch")
        spool.finish(out,chart,total,group_width=64)
    return counts

def run(n,targets,widths,kinds):
    with tempfile.TemporaryDirectory(prefix="ghx-redundancy-") as tmp:
        root=Path(tmp)
        for kind in kinds:
            src=root/"source.json";expected=fixture(src,n,kind);rows=[]
            for target in targets:
                base=root/"base.ghx";candidate=root/"focused.ghx";start=perf_counter()
                paged.pack(src,base,"fast",target,16,False,n,False,True)
                baseline=validate_paged.validate(base,n)
                if baseline["record_sha256"]!=expected:raise ValueError("baseline mismatch")
                rows.append(dict(mode="fast",block_target=target,bytes=base.stat().st_size,seconds=perf_counter()-start))
                start=perf_counter();codecs=pack_focused(src,candidate,target,n)
                report=validate_paged.validate(candidate,n)
                if report["record_sha256"]!=expected or report["actual_notes"]!=n:raise ValueError("focused mismatch")
                rows.append(dict(mode="focused",block_target=target,bytes=candidate.stat().st_size,codecs=codecs,seconds=perf_counter()-start))
                # Include a trained baseline and the existing absolute profile
                # on small fixtures; do not imply the focused candidate beats Absolute.
                trained=root/"trained.ghx"
                import train_models
                start=perf_counter();train_models.train(base,trained,n,True)
                if validate_paged.validate(trained,n)["record_sha256"]!=expected:raise ValueError("trained mismatch")
                rows.append(dict(mode="trained",block_target=target,bytes=trained.stat().st_size,seconds=perf_counter()-start))
                paths=[("fast",base),("focused",candidate),("trained",trained)]
                if n<=2000:
                    absolute=root/"absolute.ghx";start=perf_counter()
                    paged.pack(src,absolute,"absolute",target,16,False,n,False,True)
                    if validate_paged.validate(absolute,n)["record_sha256"]!=expected:raise ValueError("absolute mismatch")
                    rows.append(dict(mode="absolute",block_target=target,bytes=absolute.stat().st_size,seconds=perf_counter()-start))
                    paths.append(("absolute",absolute))
                for label,path in paths:
                    for width in widths:
                        dst=root/"candidate.gxr";restored=root/"restored.ghx";start=perf_counter()
                        result=envelope.pack(path,dst,width)
                        if envelope.restore(dst,restored,path.stat().st_size)!=result["source_sha256"]:raise ValueError("restore mismatch")
                        if validate_paged.validate(restored,n)["record_sha256"]!=expected:raise ValueError("restored record mismatch")
                        rows.append(dict(mode="research-envelope",base=label,block_target=target,chunk_width=width,bytes=result["bytes"],seconds=perf_counter()-start))
                        dst.unlink();restored.unlink()
                    path.unlink()
            best=min(rows,key=lambda x:x["bytes"])
            best_ghx=min((x for x in rows if x["mode"]!="research-envelope"),key=lambda x:x["bytes"])
            print(json.dumps({"kind":kind,"notes":n,"source_bytes":src.stat().st_size,"record_sha256":expected,
                              "best":best,"best_existing_ghx":best_ghx,"results":rows,"verified":True}),flush=True)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--notes",type=int,default=20000)
    p.add_argument("--block-targets",nargs="+",type=int,default=[65536,1048576])
    p.add_argument("--chunk-widths",nargs="+",type=int,default=[65536,1048576])
    p.add_argument("--cases",nargs="+",choices=CASES,default=CASES);a=p.parse_args()
    if not 1<=a.notes<=1000000 or any(not 1<=x<=ghx.MAX_BLOCK for x in a.block_targets) or any(x not in envelope.WIDTHS for x in a.chunk_widths):p.error("invalid research bounds")
    run(a.notes,a.block_targets,a.chunk_widths,a.cases)
if __name__=="__main__":main()
