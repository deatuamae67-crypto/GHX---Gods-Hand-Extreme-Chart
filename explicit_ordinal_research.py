"""GHXO v3/v4/v5/v6: every physical note block uses explicit fixed-width IDs.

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
import compact_global_ordinal_research as compact_global
import embedded_ordinal_index_research as embedded
import integrated_entropy_ordinal_research as integrated
import compact_explicit_directory_research as explicit
import explicit_id_audit_research as audit
import adaptive_explicit_pages_research as adaptive_pages
import explicit_compression_cache as compression_cache
import explicit_block_partition as partitioning
import joint_boundary_page_research as joint

VERSION=3
ADAPTIVE_VERSION=4
COMPACT_HEADER_VERSION=5
COMPACT_INDEX_VERSION=6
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
        require(integrated.versioned_extent(path)[0] in (VERSION,ADAPTIVE_VERSION,COMPACT_HEADER_VERSION,COMPACT_INDEX_VERSION),"explicit profile required")
        super().__init__(path,max_notes)
        if self.version not in (VERSION,ADAPTIVE_VERSION,COMPACT_HEADER_VERSION,COMPACT_INDEX_VERSION):
            self.close()
            raise ValueError("explicit profile changed")

    def snapshot(self, max_bytes):
        """Create an optional, independent, bounded direct lookup after admission."""
        import explicit_lookup_research
        return explicit_lookup_research.build(self, max_bytes)

    def audit(self,expected_record_sha256=None):
        """Return verified physical accounting, optionally bound to a trusted source digest."""
        self._stable()
        if expected_record_sha256 is not None:
            require(isinstance(expected_record_sha256,str) and
                    len(expected_record_sha256)==64 and
                    expected_record_sha256.lower()==self.record_hash.hex(),
                    "trusted ordered record digest mismatch")
        report=audit.physical_report(self._prefix_report,self.archive_size,
                                     self.sidecar_size,integrated.TRAILER.size)
        report["width_counts"]=dict(report["width_counts"])
        report["tag_counts"]=dict(report["tag_counts"])
        report["stride_counts"]=dict(report["stride_counts"])
        report["version"]=self.version
        report["trusted_digest_matched"]=expected_record_sha256 is not None
        self._stable()
        return report


def build(source,destination,global_stride=4096,local_stride=65536,max_notes=ghx.DEFAULT_LIMIT,*,version=VERSION,max_page_bytes=adaptive_pages.MAX_PAGE_BYTES,
          cache_bytes=compression_cache.DEFAULT_BYTES,compression_search='standard',index_search='standard',merge_source_blocks=False,raw_target=RAW_TARGET,key_limit=KEY_LIMIT,
          joint_search=False,align_rows=0,packing='standard'):
    require(type(version) is int and version in (VERSION,ADAPTIVE_VERSION,COMPACT_HEADER_VERSION,COMPACT_INDEX_VERSION),"explicit version")
    require(type(max_notes) is int and 0<=max_notes<1<<64,"note budget")
    require(type(global_stride) is int and global_stride in old.STRIDES and (local_stride is None or
            type(local_stride) is int and local_stride in explicit.STRIDES),"explicit stride")
    require(type(max_page_bytes) is int and 1<=max_page_bytes<=adaptive_pages.MAX_PAGE_BYTES,"page byte budget")
    require(type(cache_bytes) is int and 0<=cache_bytes<=compression_cache.MAX_BYTES,"cache byte budget")
    require(compression_search in ("standard","tuned"),"compression search")
    require(index_search in ("standard","tuned") and (version==COMPACT_INDEX_VERSION or index_search=="standard"),"index compression search")
    require(type(merge_source_blocks) is bool,"merge policy")
    require(type(align_rows) is int and 0<=align_rows<=1<<20 and
            (not align_rows or (version==6 and merge_source_blocks)),"v6 ordinal alignment requires merged blocks")
    require(type(raw_target) is int and 9<=raw_target<=(7<<20 if align_rows else RAW_TARGET),"raw block target")
    require(type(key_limit) is int and 1<=key_limit<=KEY_LIMIT,"block key limit")
    require(type(joint_search) is bool and (not joint_search or
            (version>=COMPACT_HEADER_VERSION and local_stride is None and max_page_bytes>=joint.MIN_PAGE_BYTES)),
            "joint search needs v5/v6, automatic strides and at least 384 page bytes")
    require(packing in adaptive_pages.header.PACKING and
            (packing=="standard" or (version==6 and not joint_search)),"GHE6 storage packing")
    strides=adaptive_pages.DEFAULT_STRIDES if local_stride is None else (local_stride,)
    ghx.distinct(source,destination);dest=Path(destination)
    require(not dest.exists() and not dest.is_symlink(),"destination exists")
    with tempfile.TemporaryDirectory(prefix=".ghxo-explicit-",dir=dest.parent) as tmp:
        root=Path(tmp);prefix=root/"prefix";index=root/"index";candidate=root/"candidate"
        blocks=total=logical_bits=packed_bytes=payload_bytes=0
        stride_counts={};max_raw_page_bytes=0
        with paged.PagedReader(source) as reader:
            require(reader.base_revision in (3,4),"explicit source requires untrained non-section-paged archive")
            before,_,records=old.validated_source(source,reader,max_notes)
            with prefix.open("wb") as out,tempfile.TemporaryFile() as pages,tempfile.TemporaryFile() as entries:
                spool=paged.PageSpool(pages,entries,reader.page_rows,False,True)
                out.write(ghx.HEADER.pack(b"GHX1",4))
                def verified_blocks():
                    for i in range(reader.block_count):
                        tag,count,size,digest,payload=reader.block_payload(i)
                        raw=reader.decode_payload(tag,payload,size)
                        require(len(raw)==size and ghx.digest(raw)==digest,"explicit source block digest")
                        yield bytes(raw),count
                def encode_parts():
                    for part,rows in partitioning.partition(verified_blocks(),target=raw_target,
                            key_limit=key_limit,merge=merge_source_blocks,align_rows=align_rows):
                        if not joint_search:
                            tag,wire,meta=adaptive_pages.choose(part,strides,
                                version=min(version,COMPACT_HEADER_VERSION),max_page_bytes=max_page_bytes,
                                cache_bytes=cache_bytes,compression_search=compression_search,packing=packing)
                            yield part,rows,tag,wire,meta
                            continue
                        blocks,plan=joint.choose(part,rows,max_page_bytes=max_page_bytes,
                            cache_bytes=cache_bytes,compression_search=compression_search)
                        for block,chosen in zip(blocks,plan["selected"],strict=True):
                            checked=joint.v.h.View(block.wire,len(block.raw))
                            checked.verify(ghx.digest(block.raw))
                            require(checked.stride==chosen["stride"] and checked.rows==block.rows,
                                    "joint winner geometry")
                            meta=dict(checked.audit(),stride=checked.stride,max_raw_page_bytes=chosen["max_page_bytes"])
                            yield block.raw,block.rows,audit.GHE6_TAG,block.wire,meta
                for part,rows,selected_tag,wire,meta in encode_parts():
                    require(meta["explicit_ids"]==rows and meta["logical_id_bits"]>=rows,"explicit ID accounting")
                    stride_counts[meta["stride"]]=stride_counts.get(meta["stride"],0)+1
                    max_raw_page_bytes=max(max_raw_page_bytes,meta["max_raw_page_bytes"])
                    spool.append(out.tell(),None)
                    paged.write_block(out,selected_tag,rows,len(part),ghx.digest(part),wire,True)
                    blocks+=1;total+=rows
                    require(total<=reader.total,"explicit source record count")
                    logical_bits+=meta["logical_id_bits"];packed_bytes+=meta["packed_id_bytes"]
                    payload_bytes+=len(wire)
                require(total==reader.total,"explicit total")
                spool.finish(out,reader.root_chart,total)
            require(before==old.signature_path(source),"source changed")
            chart=ghx.encode_json(reader.root_chart)
        a=prefix.stat().st_size
        with paged.PagedReader(prefix) as reader,index.open("wb") as out:
            report=integrated.verify_prefix(reader,max_notes,explicit_only=True,allow_ghe5=version>=ADAPTIVE_VERSION,allow_ghe6=version>=COMPACT_HEADER_VERSION)
            require(report["record_sha256"]==records.hex() and ghx.encode_json(reader.root_chart)==chart
                    and reader.block_count==blocks,"explicit source identity")
            source_hash=old.fingerprint(reader.file)
            if version==COMPACT_INDEX_VERSION:
                index_report=compact_global.write_index(out,old.points(reader,global_stride),
                    stride=global_stride,total=total,blocks=blocks,source_size=a,
                    source_hash=source_hash,record_hash=records,compression_search=index_search)
                count=index_report["entries"]
            else:
                out.write(compressed.HEADER.pack(compressed.MAGIC,global_stride,total,blocks,a,source_hash,records))
                count,_=compressed.write_pages(out,old.points(reader,global_stride))
            require(count==(total+global_stride-1)//global_stride,"explicit locator count")
        n=index.stat().st_size
        with candidate.open("wb") as out:
            embedded.copy_slice(prefix,out,0,a);embedded.copy_slice(index,out,0,n)
            out.write(integrated.TRAILER.pack(b"GHXO",version,a,n))
        with View(candidate,max_notes) as view:
            require(view.version==version and view.record_hash==records and view.total==total,"explicit final identity")
            report=view.audit(records.hex())
            require(report["blocks"]==blocks and report["logical_id_bits"]==logical_bits
                    and report["packed_id_bytes"]==packed_bytes and report["payload_bytes"]==payload_bytes
                    and report["stride_counts"]==stride_counts and report["max_raw_page_bytes"]==max_raw_page_bytes<=max_page_bytes,
                    "explicit encoder/reader accounting mismatch")
        os.link(candidate,dest)
    return dict(report,notes=total,source_bytes=before[2])
