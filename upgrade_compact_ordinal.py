"""Convert verified strict GHXO v3 through v5 to v6, replacing only the global index."""
import argparse
import json
import os
from pathlib import Path
import tempfile
import ghx
import explicit_ordinal_research as explicit
import ordinal_index_research as old
import embedded_ordinal_index_research as embedded
import compact_global_ordinal_research as compact

require=old.require


def upgrade(source,destination,max_notes=ghx.DEFAULT_LIMIT,*,index_search='standard'):
    """Preserve the entire note prefix and publish only a strictly smaller file.

    This migration copies the note prefix verbatim.
    The original archive is retained and both views are fully verified.
    """
    require(index_search in ('standard','tuned'),'index compression search')
    dest=Path(destination);ghx.distinct(source,dest)
    require(not dest.exists() and not dest.is_symlink(),"destination exists")
    with explicit.View(source,max_notes) as before, tempfile.TemporaryDirectory(prefix=".ghxo-index-",dir=dest.parent) as tmp:
        require(before.version in (3,4,5),"upgrade requires strict GHXO v3 through v5")
        before._stable()
        prefix=before.archive_size;index=Path(tmp)/"index";candidate=Path(tmp)/"candidate"
        with index.open("wb") as out:
            report=compact.write_index(out,old.points(before.reader,before.stride),
                stride=before.stride,total=before.total,blocks=before.blocks,source_size=prefix,
                source_hash=before.archive_hash,record_hash=before.record_hash,compression_search=index_search)
        n=index.stat().st_size
        require(n==report["index_bytes"] and n<before.sidecar_size,"compact index did not strictly shrink")
        with candidate.open("wb") as out:
            embedded.copy_slice(source,out,0,prefix)
            embedded.copy_slice(index,out,0,n)
            out.write(embedded.TRAILER.pack(b"GHXO",6,prefix,n))
            out.flush();os.fsync(out.fileno())
        with explicit.View(candidate,max_notes) as after:
            require(after.version==6 and after.archive_size==prefix and after.archive_hash==before.archive_hash
                    and after.record_hash==before.record_hash and after.total==before.total
                    and after.blocks==before.blocks and after.stride==before.stride,"upgraded archive identity")
            result=after.audit(before.record_hash.hex())
            original=before.audit(before.record_hash.hex())
            require(all(result[k]==original[k] for k in ("explicit_ids","logical_id_bits","packed_id_bytes",
                    "payload_bytes","tag_counts","stride_counts","max_raw_page_bytes")),"note accounting changed")
            require(result["total_bytes"]<original["total_bytes"],"upgraded archive not smaller")
        before._stable()
        require(old.signature_path(source)==before.source_signature,"source path changed")
        os.link(candidate,dest)
    return dict(result,original_bytes=original["total_bytes"],original_index_bytes=original["index_bytes"],
                saved_bytes=original["total_bytes"]-result["total_bytes"])


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source");p.add_argument("destination");p.add_argument("--max-notes",type=int,default=ghx.DEFAULT_LIMIT)
    p.add_argument('--index-search',choices=('standard','tuned'),default='standard')
    a=p.parse_args()
    print(json.dumps(upgrade(a.source,a.destination,a.max_notes,index_search=a.index_search),indent=2,sort_keys=True))


if __name__=="__main__":main()
