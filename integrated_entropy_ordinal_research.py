"""GHXO v2 research: global ordinal index plus local indexed entropy blocks.
One stored representation per block; no duplicate archive of original notes.
"""
import hashlib
import os
from pathlib import Path
import tempfile
import ghx
import ghx_paged as paged
import validate_paged
import ordinal_index_research as old
import compressed_ordinal_index_research as compressed
import compact_global_ordinal_research as compact_global
import embedded_ordinal_index_research as embedded
import compact_entropy_index_research as compact
import adaptive_entropy_index_research as adaptive

TRAILER=embedded.TRAILER
Slice=embedded.Slice
prefix_hash=embedded.prefix_hash
require=old.require
import indexed_multisymbol_entropy_research as multi
import compact_frequency_entropy_research as frequency
import compact_dictionary_entropy_research as dictionary
import higher_order_entropy_research as higher
import wide_entropy_research as wide
import compact_wide_index_research as wide_index
import wide_context_entropy_research as wide_context
import compact_context_models_research as compact_context
import small_sparse_entropy_research as small_sparse
import compact_explicit_directory_research as explicit
import explicit_id_audit_research as explicit_audit
import compact_explicit_dictionary_research as explicit_dictionary
EXPLICIT_TAG=explicit_audit.TAG
import compact_explicit_header_research as explicit_header
GHE5_TAG=explicit_audit.GHE5_TAG
GHE6_TAG=explicit_audit.GHE6_TAG
TAGS={43:compact,44:adaptive,45:multi,46:frequency,47:dictionary,48:higher,49:wide,50:wide_index,51:wide_context,52:compact_context,53:small_sparse,EXPLICIT_TAG:explicit,GHE5_TAG:explicit_dictionary,GHE6_TAG:explicit_header}

def versioned_extent(path):
    size=Path(path).stat().st_size
    require(size>=60+105+TRAILER.size,"short research archive")
    with open(path,"rb") as f:
        f.seek(size-TRAILER.size)
        tag,v,a,n=TRAILER.unpack(ghx.exact_read(f,TRAILER.size))
    require(tag==b"GHXO" and v in (2,3,4,5,6) and a>=60 and n>=(105 if v==6 else 136) and a+n+TRAILER.size==size,"research trailer")
    return v,a,n

def extent(path):
    _,a,n=versioned_extent(path)
    return a,n

def verify_prefix(reader,budget,*,explicit_only=False,allow_ghe5=False,allow_ghe6=False):
    require(reader.revision==4 and not reader.indexed and type(budget) is int and 0<=reader.total<=budget<2**64,"research layout/budget")
    if explicit_only:
        # Only the syntax verdict for immutable short JSON values is shared.
        # Every ID is still decoded, ordered, checked against its section,
        # visited and included in both digests. The set is local to this open.
        validated = set()
        def check_record(section,note):
            require(0<=section<len(reader.sections) and "sectionNotes" in reader.sections[section]
                    and 0<len(note)<=ghx.MAX_NOTE,"invalid explicit record")
            if len(note) > 128:
                ghx.validate_note(ghx.decode_json(note))
            elif note not in validated:
                ghx.validate_note(ghx.decode_json(note))
                if len(validated) == 4096:
                    validated.clear()
                validated.add(note)
        report=explicit_audit.audit_blocks(
            (reader.block_payload(i) for i in range(reader.block_count)),
            reader.total,budget,record_check=check_record,allow_ghe5=allow_ghe5,allow_ghe6=allow_ghe6)
        require(report["blocks"]==reader.block_count,"explicit block accounting")
        return report
    h=hashlib.sha256();total=0;previous=-1
    for i in range(reader.block_count):
        tag,count,size,digest,payload=reader.block_payload(i)
        require(tag not in (EXPLICIT_TAG,GHE5_TAG,GHE6_TAG),"research profile/block mismatch")
        raw=TAGS[tag].decode(payload,size) if tag in TAGS else reader.decode_payload(tag,payload,size)
        require(len(raw)==size and ghx.digest(raw)==digest,"research block digest")
        pos=0
        for _ in range(count):
            require(pos+8<=size,"short research record")
            section,n=ghx.RECORD.unpack_from(raw,pos);pos+=8
            require(previous<=section<len(reader.sections) and "sectionNotes" in reader.sections[section]
                    and 0<n<=ghx.MAX_NOTE and pos+n<=size,"invalid research record")
            ghx.validate_note(ghx.decode_json(raw[pos:pos+n]));pos+=n;previous=section
        require(pos==size,"research record extent")
        total+=count;require(total<=reader.total,"research total overflow");h.update(raw)
    require(total==reader.total,"research total mismatch")
    return dict(actual_notes=total,record_sha256=h.hexdigest())

class View(compressed.View):
    """Fully verify on open; query compressed source and index in place."""
    def __init__(self,path,max_notes=ghx.DEFAULT_LIMIT):
        before=old.signature_path(path)
        self.version,a,n=versioned_extent(path)
        self.reader=paged.PagedReader(path,logical_size=a)
        self.index=None
        try:
            self.index=Slice(path,a,n)
            self.source_signature=old.signature_fd(self.reader.file.fileno())
            self.index_signature=old.signature_fd(self.index.fileno())
            require(before==self.source_signature==self.index_signature==old.signature_path(path),
                    "embedded ordinal source identity")
            report=verify_prefix(self.reader,max_notes,explicit_only=self.version>=3,allow_ghe5=self.version>=4,allow_ghe6=self.version>=5)
            digest=prefix_hash(self.reader.file,a)
            self.compact_index=None
            if self.version==6:
                idx=compact_global.View(self.index,n)
                idx.verify(old.points(self.reader,idx.stride),source_hash=digest,
                           record_hash=bytes.fromhex(report["record_sha256"]),
                           total=self.reader.total,blocks=self.reader.block_count,source_size=a)
                self.compact_index=idx
                self.stride,self.total,self.blocks=idx.stride,idx.total,idx.blocks
                self.record_hash=idx.record_hash
                self.entries,self.pages=idx.entries,idx.pages
                self.directory=idx.directory
                self.archive_size=a;self.sidecar_size=n;self.archive_hash=digest
            else:
                magic,self.stride,self.total,self.blocks,source_size,source_hash,self.record_hash=compressed.HEADER.unpack(
                    ghx.exact_read(self.index,compressed.HEADER.size))
                require(magic==compressed.MAGIC and self.stride in old.STRIDES,"invalid embedded index header")
                require(source_size==a and self.total==self.reader.total and self.blocks==self.reader.block_count,"embedded ordinal source counters")
                self.entries=(self.total+self.stride-1)//self.stride
                self.pages=(self.entries+compressed.PAGE_ROWS-1)//compressed.PAGE_ROWS
                self.directory=n-old.DIGEST-(self.pages+1)*compressed.U64.size
                require(self.directory>=compressed.HEADER.size,"embedded locator directory extent")
                require(source_hash==digest and self.record_hash==bytes.fromhex(report["record_sha256"])
                        and report["actual_notes"]==self.total,"embedded source binding")
                self.archive_size=a;self.sidecar_size=n;self.archive_hash=digest
                self.index.seek(compressed.HEADER.size);h=hashlib.sha256()
                left=n-compressed.HEADER.size-old.DIGEST
                while left:
                    chunk=ghx.exact_read(self.index,min(left,old.CHUNK));h.update(chunk);left-=len(chunk)
                require(ghx.exact_read(self.index,old.DIGEST)==h.digest(),"embedded index digest")
                require(self.offset(0)==compressed.HEADER.size and self.offset(self.pages)==self.directory,"embedded directory boundaries")
                expected=iter(old.points(self.reader,self.stride))
                for page in range(self.pages):
                    for pair in self.read_page(page):
                        require(next(expected,None)==compressed.ENTRY.pack(*pair),"embedded locator mismatch")
                require(next(expected,None) is None,"missing embedded locators")
            self._stable()
            require(before==old.signature_path(path),"embedded source changed during verification")
            self._prefix_report=report
            self.cached=None;self.page_cache=None;self.entropy_cache=None
        except BaseException:
            self.close();raise

    def offset(self,i):
        if self.compact_index is not None:
            return self.compact_index.header_size+self.compact_index.offset(i)
        return super().offset(i)

    def read_page(self,i):
        if self.compact_index is not None:return self.compact_index.read_page(i)
        return super().read_page(i)

    def locator(self,bucket):
        if self.compact_index is not None:return self.compact_index.locator(bucket)
        return super().locator(bucket)

    def record_at(self,i):
        if type(i) is not int or not 0<=i<self.total:raise IndexError("note ordinal")
        self._stable()
        cached=self.entropy_cache
        if cached is not None and cached[0]<=i<cached[0]+cached[1].rows:
            result=cached[1].record_at(i-cached[0]);self._stable();return result
        block,first,count,_=self._locate(i)
        tag,n,size,digest,payload=self.reader.block_payload(block)
        require(n==count,"research block count changed")
        if tag not in TAGS:return super().record_at(i)
        local=TAGS[tag].View(payload,size)
        require(local.rows==count,"research local count")
        # Full prefix verification on the same immutable descriptors checked
        # all raw hashes and all checkpoints. Do not repeat raw expansion.
        local.verified=True
        self.entropy_cache=(first,local)
        result=local.record_at(i-first);self._stable();return result

def build(source,destination,global_stride=4096,local_stride=4096,max_notes=ghx.DEFAULT_LIMIT,force_indexed=False):
    require(global_stride in old.STRIDES and local_stride in compact.STRIDES,"research stride")
    ghx.distinct(source,destination);dest=Path(destination)
    require(not dest.exists() and not dest.is_symlink(),"destination exists")
    with tempfile.TemporaryDirectory(prefix=".ghxo-local-",dir=dest.parent) as tmp:
        prefix=Path(tmp)/"prefix";index=Path(tmp)/"index";candidate=Path(tmp)/"candidate"
        selected=0;indexed_notes=0
        with paged.PagedReader(source) as reader:
            require(reader.base_revision in (3,4),"research source requires untrained non-section-paged archive")
            before,source_hash,records=old.validated_source(source,reader,max_notes)
            with prefix.open("wb") as out,tempfile.TemporaryFile() as pages,tempfile.TemporaryFile() as entries:
                spool=paged.PageSpool(pages,entries,reader.page_rows,False,True)
                out.write(ghx.HEADER.pack(b"GHX1",4))
                for i in range(reader.block_count):
                    tag,count,size,digest,payload=reader.block_payload(i)
                    raw=reader.decode_payload(tag,payload,size)
                    require(ghx.digest(raw)==digest,"source block digest")
                    choices=[]
                    for w,_ in compact.candidates(raw,(local_stride,)):
                        choices.append((len(w),43,w))
                        a=adaptive.adapt(w,size)
                        if a is not None:choices.append((len(a[0]),44,a[0]))
                    for w,_ in multi.candidates(raw,(local_stride,)):
                        choices.append((len(w),45,w))
                        item=frequency.compact(w,size)
                        if item is not None and len(item[0])<len(w):
                            choices.append((len(item[0]),46,item[0]))
                        if item is not None:
                            d=dictionary.compact(item[0],size)
                            if d is not None and len(d[0])<min(len(w),len(item[0])):
                                choices.append((len(d[0]),47,d[0]))
                    for w,_ in higher.candidates(raw,(local_stride,)):
                        choices.append((len(w),48,w))
                    for w,_ in wide.candidates(raw,(local_stride,)):
                        choices.append((len(w),49,w))
                        indexed_wire,_=wide_index.compact(w,size)
                        if len(indexed_wire)<len(w):
                            choices.append((len(indexed_wire),50,indexed_wire))
                    for w,_ in wide_context.candidates(raw,(local_stride,)):
                        choices.append((len(w),51,w))
                        item=compact_context.compact(w,size)
                        if item is not None and len(item[0])<len(w):
                            choices.append((len(item[0]),52,item[0]))
                    for w,_ in small_sparse.candidates(raw,(local_stride,)):
                        choices.append((len(w),53,w))
                    if choices:
                        length,t,w=min(choices)
                        if force_indexed or length<len(payload):
                            tag,payload=t,w;selected+=1;indexed_notes+=count
                    spool.append(out.tell(),None)
                    paged.write_block(out,tag,count,size,digest,payload,True)
                spool.finish(out,reader.root_chart,reader.total)
            require(before==old.signature_path(source),"source changed")
            chart=ghx.encode_json(reader.root_chart);total=reader.total
        a=prefix.stat().st_size
        with paged.PagedReader(prefix) as reader,index.open("wb") as out:
            report=verify_prefix(reader,max_notes)
            require(report["record_sha256"]==records.hex() and ghx.encode_json(reader.root_chart)==chart,"research source identity")
            out.write(compressed.HEADER.pack(compressed.MAGIC,global_stride,total,reader.block_count,a,old.fingerprint(reader.file),records))
            count,_=compressed.write_pages(out,old.points(reader,global_stride))
            require(count==(total+global_stride-1)//global_stride,"research locator count")
        n=index.stat().st_size
        with candidate.open("wb") as out:
            embedded.copy_slice(prefix,out,0,a);embedded.copy_slice(index,out,0,n)
            out.write(TRAILER.pack(b"GHXO",2,a,n))
        with View(candidate,max_notes) as view:
            require(view.record_hash==records,"research final identity")
        os.link(candidate,dest)
    return dict(notes=total,indexed_notes=indexed_notes,indexed_blocks=selected,source_bytes=before[2],
                prefix_bytes=a,index_bytes=n,total_bytes=a+n+TRAILER.size,record_sha256=records.hex())
