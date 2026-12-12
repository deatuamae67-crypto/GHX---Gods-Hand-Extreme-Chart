"""GHXO v3: every physical note block is GHE4 explicit fixed-width IDs.

Reblock contiguous source records when necessary. No fallback to joint
entropy or count-based note grammars. This remains a research wrapper.
"""
import os
from pathlib import Path
import tempfile
import ghx
import ghx_paged as paged
import ordinal_index_research as old
import compressed_ordinal_index_research as compressed
import embedded_ordinal_index_research as embedded
import integrated_entropy_ordinal_research as integrated
import compact_explicit_directory_research as explicit

VERSION=3
TAG=integrated.EXPLICIT_TAG
RAW_TARGET=4<<20
KEY_LIMIT=4096
require=old.require


def chunks(raw):
    """Preserve exact contiguous record bytes; bound distinct keys and raw extent."""
    require(0<len(raw)<=ghx.MAX_BLOCK,"explicit source extent")
    start=pos=rows=0;keys=set()
    while pos<len(raw):
        require(pos+8<=len(raw),"short explicit record")
        section,n=ghx.RECORD.unpack_from(raw,pos)
        end=pos+8+n
        require(0<n<=ghx.MAX_NOTE and end<=len(raw),"explicit record extent")
        key=(section,raw[pos+8:end])
        if rows and (end-start>RAW_TARGET or (key not in keys and len(keys)==KEY_LIMIT)):
            yield raw[start:pos],rows
            start=pos;rows=0;keys.clear()
        keys.add(key);rows+=1;pos=end
    if rows:yield raw[start:pos],rows


class View(integrated.View):
    def __init__(self,path,max_notes=ghx.DEFAULT_LIMIT):
        require(integrated.versioned_extent(path)[0]==VERSION,"explicit profile required")
        super().__init__(path,max_notes)
        if self.version!=VERSION:
            self.close()
            raise ValueError("explicit profile changed")


def build(source,destination,global_stride=4096,local_stride=65536,max_notes=ghx.DEFAULT_LIMIT):
    require(global_stride in old.STRIDES and local_stride in explicit.STRIDES,"explicit stride")
    ghx.distinct(source,destination);dest=Path(destination)
    require(not dest.exists() and not dest.is_symlink(),"destination exists")
    with tempfile.TemporaryDirectory(prefix=".ghxo-explicit-",dir=dest.parent) as tmp:
        root=Path(tmp);prefix=root/"prefix";index=root/"index";candidate=root/"candidate"
        blocks=total=logical_bits=packed_bytes=payload_bytes=0
        with paged.PagedReader(source) as reader:
            require(reader.base_revision in (3,4),"explicit source requires untrained non-section-paged archive")
            before,_,records=old.validated_source(source,reader,max_notes)
            with prefix.open("wb") as out,tempfile.TemporaryFile() as pages,tempfile.TemporaryFile() as entries:
                spool=paged.PageSpool(pages,entries,reader.page_rows,False,True)
                out.write(ghx.HEADER.pack(b"GHX1",4))
                for i in range(reader.block_count):
                    tag,count,size,digest,payload=reader.block_payload(i)
                    raw=reader.decode_payload(tag,payload,size)
                    require(len(raw)==size and ghx.digest(raw)==digest,"explicit source block digest")
                    found=0
                    for part,rows in chunks(raw):
                        choices=explicit.candidates(part,(local_stride,))
                        require(bool(choices),"no eligible explicit payload")
                        wire,meta=min(choices,key=lambda p:len(p[0]))
                        require(meta["explicit_ids"]==rows and meta["logical_id_bits"]>=rows,"explicit ID accounting")
                        spool.append(out.tell(),None)
                        paged.write_block(out,TAG,rows,len(part),ghx.digest(part),wire,True)
                        blocks+=1;found+=rows;total+=rows
                        logical_bits+=meta["logical_id_bits"];packed_bytes+=meta["packed_id_bytes"]
                        payload_bytes+=len(wire)
                    require(found==count and total<=reader.total,"explicit source record count")
                require(total==reader.total,"explicit total")
                spool.finish(out,reader.root_chart,total)
            require(before==old.signature_path(source),"source changed")
            chart=ghx.encode_json(reader.root_chart)
        a=prefix.stat().st_size
        with paged.PagedReader(prefix) as reader,index.open("wb") as out:
            report=integrated.verify_prefix(reader,max_notes,explicit_only=True)
            require(report["record_sha256"]==records.hex() and ghx.encode_json(reader.root_chart)==chart
                    and reader.block_count==blocks,"explicit source identity")
            out.write(compressed.HEADER.pack(compressed.MAGIC,global_stride,total,blocks,a,old.fingerprint(reader.file),records))
            count,_=compressed.write_pages(out,old.points(reader,global_stride))
            require(count==(total+global_stride-1)//global_stride,"explicit locator count")
        n=index.stat().st_size
        with candidate.open("wb") as out:
            embedded.copy_slice(prefix,out,0,a);embedded.copy_slice(index,out,0,n)
            out.write(integrated.TRAILER.pack(b"GHXO",VERSION,a,n))
        with View(candidate,max_notes) as view:
            require(view.record_hash==records and view.total==total,"explicit final identity")
        os.link(candidate,dest)
    return dict(version=VERSION,notes=total,explicit_ids=total,blocks=blocks,
                logical_id_bits=logical_bits,packed_id_bytes=packed_bytes,payload_bytes=payload_bytes,
                source_bytes=before[2],prefix_bytes=a,index_bytes=n,total_bytes=a+n+integrated.TRAILER.size,
                record_sha256=records.hex())
