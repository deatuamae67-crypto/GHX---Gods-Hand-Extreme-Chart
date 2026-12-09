"""Two-pass archive-trained compression. Select by full-file size, not payload alone."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import zlib
import ghx
import ghx_paged as paged
import ghx_trained as trained
from ghx_sections import SectionCopy
import validate_paged

def fingerprint(path):
    h=hashlib.sha256()
    with open(path,"rb") as f:
        for chunk in iter(lambda:f.read(1<<20),b""):h.update(chunk)
    return h.digest()

def train(source,destination,max_notes=ghx.DEFAULT_LIMIT,force=False):
    ghx.distinct(source,destination);dest=Path(destination);source=Path(source)
    if dest.exists() or dest.is_symlink():ghx.fail("destination exists")
    original=fingerprint(source);report=validate_paged.validate(source,max_notes)
    counts=[[0]*256 for _ in range(5)]
    with paged.PagedReader(source) as r:
        if r.base_revision not in (4,6):ghx.fail("training requires untrained base revision 4 or 6")
        group_width=r.grouped.width if r.grouped else 0
        target_revision=8 if group_width else r.base_revision+1
        for i in range(r.block_count):
            codec,n,size,digest,payload=r.block_payload(i)
            raw=r.decode_payload(codec,payload,size)
            if ghx.digest(raw)!=digest:ghx.fail("source block hash mismatch")
            try:_,streams=trained.columns(raw)
            except ValueError:continue
            for hist,stream in zip(counts,streams):
                for b,k in Counter(stream).items():hist[b]+=k
        models=[trained.normalize(f) for f in counts]
        with tempfile.TemporaryDirectory(prefix=".ghx-train-",dir=dest.parent) as tmp:
            candidate=Path(tmp)/"candidate.ghx";used=0
            with candidate.open("wb") as out,tempfile.TemporaryFile(dir=tmp) as pages,tempfile.TemporaryFile(dir=tmp) as entries:
                spool=paged.PageSpool(pages,entries,r.page_rows,r.indexed,True,models)
                out.write(ghx.HEADER.pack(b"GHX1",target_revision))
                for i in range(r.block_count):
                    codec,n,size,digest,payload=r.block_payload(i)
                    raw=r.decode_payload(codec,payload,size)
                    if ghx.digest(raw)!=digest:ghx.fail("source block hash mismatch")
                    try:
                        alternative=trained.encode(raw,models)
                        if len(alternative)<len(payload) and trained.decode(alternative,size,models,ghx.decompress)==raw:
                            codec,payload=27,alternative;used+=1
                    except ValueError:pass
                    spool.append(out.tell(),[str(x) for x in r.temporal[i]] if r.indexed else None)
                    paged.write_block(out,codec,n,size,digest,payload,True)
                spool.finish(out,r.root_chart,r.total,SectionCopy(r.sections) if r.base_revision==6 else None,group_width);out.flush();os.fsync(out.fileno())
            if validate_paged.validate(candidate,max_notes)!=report:ghx.fail("trained archive verification failed")
            with paged.PagedReader(candidate) as check:
                if check.base_revision!=r.base_revision+1 or (check.grouped.width if check.grouped else 0)!=group_width or ghx.encode_json(check.root_chart)!=ghx.encode_json(r.root_chart):ghx.fail("trained chart metadata mismatch")
            if fingerprint(source)!=original:ghx.fail("source changed")
            before=source.stat().st_size;after=candidate.stat().st_size
            selected=force or after<before
            if not selected:
                shutil.copyfile(source,candidate)
                if fingerprint(candidate)!=original:ghx.fail("source copy changed")
                with candidate.open("rb+") as f:os.fsync(f.fileno())
            os.link(candidate,dest)
    return {"actual_notes":report["actual_notes"],"source_bytes":before,"candidate_bytes":after,
            "bytes":after if selected else before,"trained_blocks":used,"revision":target_revision if selected else r.revision,"valid":True}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("source");p.add_argument("destination")
    p.add_argument("--max-notes",type=int,default=ghx.DEFAULT_LIMIT)
    p.add_argument("--force",action="store_true",help="retain experimental candidate even if larger")
    a=p.parse_args()
    try:print(json.dumps(train(a.source,a.destination,a.max_notes,a.force)))
    except (ValueError,OSError,EOFError,zlib.error) as e:p.exit(1,str(e)+"\n")

if __name__=="__main__":
    main()
