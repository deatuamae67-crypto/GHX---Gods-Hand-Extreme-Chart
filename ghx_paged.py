"""Experimental revision 3: single-file paged block directory.

Only auxiliary offsets/bounds are paged. BLK1 records and codecs are unchanged.
The root chart skeleton is still materialized; this is not constant-memory
metadata parsing. Source must remain immutable during conversion/reading.
"""
import argparse
from collections import OrderedDict
from collections.abc import Sequence
import hashlib
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import zlib

import ghx
import ghx_index
import ghx_segment
import ghx_trained
import ghx_sections

ENTRY=struct.Struct("<QQII32s")
PAGE_ROWS_MAX=4096
PAGE_BYTES_MAX=8<<20
ROOT=struct.Struct("<BQ")


def envelope(raw):
    packed=zlib.compress(raw,9)
    return ROOT.pack(1,len(raw))+packed if len(packed)<len(raw) else ROOT.pack(0,len(raw))+raw


def expand(data,n,compressed):
    if not compressed:
        if len(data)!=n:ghx.fail("invalid stored page size")
        return data
    obj=zlib.decompressobj()
    raw=obj.decompress(data,n+1)
    if len(raw)!=n or not obj.eof or obj.unused_data or obj.unconsumed_tail:
        ghx.fail("invalid compressed page")
    return raw


def put_var(out,n):
    if not 0<=n<2**64:ghx.fail("page integer overflow")
    while n>=128:out.append((n&127)|128);n>>=7
    out.append(n)


def compact_page(rows,indexed):
    """Delta-coded block offsets; bounds remain individually encoded."""
    out=bytearray(b"PGD1")
    previous=rows[0][0]
    for row in rows[1:]:
        put_var(out,row[0]-previous);previous=row[0]
    if indexed:
        for column in range(3):
            for row in rows:
                token=row[1][column].encode("ascii")
                put_var(out,len(token));out.extend(token)
    return bytes(out)


def encode_page(raw,indexed):
    if not 0<len(raw)<=PAGE_BYTES_MAX:ghx.fail("page exceeds 8 MiB; choose fewer rows")
    compact=compact_page(ghx.decode_json(raw),indexed)
    candidates=[]
    for data in (raw,compact):
        if len(data)>PAGE_BYTES_MAX:continue
        compressed=zlib.compress(data,9)
        stored=compressed if len(compressed)<len(data) else data
        candidates.append((stored,len(data)))
    return min(candidates,key=lambda x:(len(x[0]),x[1]))


def decode_page(raw,first,count,indexed):
    if not raw.startswith(b"PGD1"):return ghx.decode_json(raw)
    pos=4
    def var():
        nonlocal pos
        n=0
        for i in range(10):
            if pos>=len(raw):ghx.fail("truncated compact page varint")
            b=raw[pos];pos+=1
            if i==9 and b>1:ghx.fail("compact page integer overflow")
            n|=(b&127)<<(7*i)
            if b<128:
                if i and b==0:ghx.fail("noncanonical compact page varint")
                return n
        ghx.fail("unterminated compact page varint")
    rows=[[first]]
    for _ in range(count-1):
        gap=var()
        if not gap or rows[-1][0]+gap>=2**64:ghx.fail("invalid compact page gap")
        rows.append([rows[-1][0]+gap])
    if indexed:
        for row in rows:row.append([])
        for column in range(3):
            for row in rows:
                n=var()
                if not 0<n<=ghx_index.MAX_TOKEN or n>len(raw)-pos:ghx.fail("invalid compact bound")
                row[1].append(raw[pos:pos+n].decode("ascii"));pos+=n
    if pos!=len(raw):ghx.fail("trailing compact page data")
    return rows


class Column(Sequence):
    def __init__(self,reader,index):self.reader,self.index=reader,index
    def __len__(self):return self.reader.block_count
    def __getitem__(self,i):
        if not isinstance(i,int):raise TypeError("paged index requires integer")
        if i<0:i+=len(self)
        if not 0<=i<len(self):raise IndexError(i)
        page,row=divmod(i,self.reader.page_rows)
        return self.reader.page(page)[row][self.index]


class PagedReader(ghx.Reader):
    def __init__(self,path,cache_pages=2,*,logical_size=None,trust_directory=False):
        if type(cache_pages) is not int or not 1<=cache_pages<=16:
            ghx.fail("page cache must be 1..16")
        self.cache_pages=cache_pages
        self.logical_size=logical_size;self.trust_directory=trust_directory
        self.cache=OrderedDict()
        super().__init__(path)

    def _open(self):
        f=self.file
        magic,revision=ghx.HEADER.unpack(ghx.exact_read(f,8))
        if magic!=b"GHX1" or revision not in (3,4,5,6,7,8):ghx.fail("expected paged revision 3..8")
        wire_revision=revision
        size=f.seek(0,os.SEEK_END)
        if self.logical_size is not None:
            if type(self.logical_size) is not int or not 60<=self.logical_size<=size:ghx.fail("invalid logical archive extent")
            size=self.logical_size
        if size<60:ghx.fail("truncated paged archive")
        f.seek(size-52)
        tag,start,length,checksum=ghx.FOOTER.unpack(ghx.exact_read(f,52))
        if tag!=(b"GHP8" if revision==8 else b"GHP7" if revision==7 else b"GHP6" if revision in (6,7) else b"GHP5" if revision in (5,7) else b"GHP4" if revision==4 else b"GHP3") or not 8<=start<=size-52 or not ROOT.size<length<=ghx.manifest_budget()+ROOT.size or start+length+52!=size:
            ghx.fail("invalid paged root bounds")
        f.seek(start);stored=ghx.exact_read(f,length)
        if ghx.digest(stored)!=checksum:ghx.fail("paged root hash mismatch")
        mode,n=ROOT.unpack_from(stored)
        if mode not in (0,1) or not 0<n<=ghx.manifest_budget():
            ghx.fail("invalid root envelope")
        if (mode==0 and len(stored)-ROOT.size!=n) or (mode==1 and len(stored)-ROOT.size>=n):
            ghx.fail("invalid root storage size")
        root=ghx.decode_json(expand(stored[ROOT.size:],n,mode))
        keys={"chart","notes","blocks","page_rows","block_end","directory","directory_sha256","indexed"}
        if wire_revision==8:
            if type(root) is not dict or type(root.get("base_revision")) is not int or root["base_revision"] not in (4,5,6,7):ghx.fail("invalid grouped base revision")
            revision=root["base_revision"];keys.update(("base_revision","directory_groups"))
        self.base_revision=revision;self.grouped=None
        if revision in (5,7):keys.add("models")
        if revision in (6,7):keys.update(ghx_sections.KEYS)
        if type(root) is not dict or set(root)!=keys:ghx.fail("invalid paged root schema")
        self.models=ghx_trained.check_models(root["models"]) if revision in (5,7) else None
        self.root_chart=root["chart"];self.sections=ghx.sections_of(self.root_chart)
        if revision in (6,7) and self.sections:ghx.fail("section-paged root notes must be empty")
        self.total=root["notes"];self.block_count=root["blocks"];self.page_rows=root["page_rows"]
        self.end=root["block_end"];self.directory=root["directory"]
        self.indexed=root["indexed"]
        if any(type(x) is not int or not 0<=x<2**64 for x in
               (self.total,self.block_count,self.page_rows,self.end,self.directory)):
            ghx.fail("invalid paged integer")
        if not 1<=self.page_rows<=PAGE_ROWS_MAX or type(self.indexed) is not bool:
            ghx.fail("invalid paged layout")
        self.page_count=(self.block_count+self.page_rows-1)//self.page_rows
        block_directory_end=self.directory+self.page_count*ENTRY.size
        directory_end=root["section_start"] if revision in (6,7) else start
        if type(directory_end) is not int or not 8<=self.end<=self.directory<=directory_end<=start or (wire_revision!=8 and block_directory_end!=directory_end):
            ghx.fail("invalid directory extent")
        if self.block_count>sys.maxsize:ghx.fail("block count exceeds process sequence range")
        if self.block_count>(self.end-8)//(36 if revision>=4 else 53) or self.block_count>self.total:
            ghx.fail("impossible block count")
        if not self.block_count and (self.end!=8 or self.total):
            ghx.fail("invalid empty archive")
        expected=root["directory_sha256"]
        if type(expected) is not str or len(expected)!=64:ghx.fail("invalid directory digest")
        if wire_revision==8:
            from ghx_grouped import Directory
            self.grouped=Directory(f,self.directory,directory_end,self.page_count,root["directory_groups"],self.end,expected,self.trust_directory)
            block_directory_end=directory_end
        # Authenticate the entire small fixed-record directory by streaming.
        # Keep no list of page entries in RAM.
        if not self.trust_directory:
            h=hashlib.sha256();next_page=self.end;previous=7
            for i in range(self.page_count):
                if self.grouped is None:
                    f.seek(self.directory+i*ENTRY.size);entry=ghx.exact_read(f,ENTRY.size);h.update(entry)
                    pos,first,stored_len,raw_len,_=ENTRY.unpack(entry)
                else:pos,first,stored_len,raw_len,_=self.grouped.entry(i)
                if pos!=next_page or not 0<stored_len<=raw_len<=PAGE_BYTES_MAX or not previous<first<self.end:
                    ghx.fail("invalid page entry")
                if i==0 and first!=8:ghx.fail("invalid first block")
                next_page+=stored_len;previous=first
            if next_page!=self.directory or (self.grouped is None and h.hexdigest()!=expected):
                ghx.fail("directory extent or hash mismatch")
        if revision in (6,7):self.sections=ghx_sections.Sections(f,root,start,block_directory_end,self.cache_pages,self.trust_directory)
        self.revision=wire_revision;self.compressed_manifest=bool(mode)
        self.manifest=root
        self.offsets=Column(self,0)
        self.temporal=Column(self,1) if self.indexed else None

    def records(self,limit=ghx.DEFAULT_LIMIT):
        if self.trust_directory:ghx.fail("full validation requires authenticated directories")
        return super().records(limit)

    @property
    def chart(self):
        """Explicit full metadata materialization for compatibility callers."""
        if self.base_revision not in (6,7):return self.root_chart
        song=dict(self.root_chart["song"]);song["notes"]=list(self.sections)
        result=dict(self.root_chart);result["song"]=song
        return result

    def decode_payload(self,codec,payload,size):
        if codec==27:
            if self.models is None:ghx.fail("trained codec requires revision 5 or 7")
            return ghx_trained.decode(payload,size,self.models,ghx.decompress)
        return ghx.decompress(codec,payload,size)

    def entry(self,i):
        if not 0<=i<self.page_count:ghx.fail("invalid directory page index")
        if self.grouped is not None:return self.grouped.entry(i)
        self.file.seek(self.directory+i*ENTRY.size)
        return ENTRY.unpack(ghx.exact_read(self.file,ENTRY.size))

    def page(self,i):
        if i in self.cache:
            self.cache.move_to_end(i);return self.cache[i]
        pos,first,stored_len,raw_len,checksum=self.entry(i)
        if not (self.end<=pos<=self.directory and 0<stored_len<=raw_len<=PAGE_BYTES_MAX and stored_len<=self.directory-pos and 8<=first<self.end and (i or first==8)):
            ghx.fail("invalid directory page entry")
        self.file.seek(pos);stored=ghx.exact_read(self.file,stored_len)
        if ghx.digest(stored)!=checksum:ghx.fail("page hash mismatch")
        count=min(self.page_rows,self.block_count-i*self.page_rows)
        rows=decode_page(expand(stored,raw_len,stored_len<raw_len),first,count,self.indexed)
        ceiling=self.entry(i+1)[1] if i+1<self.page_count else self.end
        if not first<ceiling<=self.end or (i+1<self.page_count and ceiling==self.end):ghx.fail("invalid next page offset")
        if type(rows) is not list or len(rows)!=count:ghx.fail("invalid page row count")
        result=[];previous=first-1
        for row in rows:
            if type(row) is not list or len(row)!=(2 if self.indexed else 1):
                ghx.fail("invalid page row")
            offset=row[0]
            if type(offset) is not int or not previous<offset<ceiling:
                ghx.fail("invalid page block offset")
            result.append((offset,ghx_index.parse_entry(row[1]) if self.indexed else None))
            previous=offset
        if result[0][0]!=first:ghx.fail("page first offset mismatch")
        self.cache[i]=result
        if len(self.cache)>self.cache_pages:self.cache.popitem(last=False)
        return result


class PageSpool:
    """Bounded current page, temporary disk streams for pages and entries."""
    def __init__(self,pages,entries,page_rows,indexed,compact_blocks=False,models=None):
        self.models=models
        if models is not None and not compact_blocks:ghx.fail("trained models require compact blocks")
        self.compact_blocks=compact_blocks
        self.pages,self.entries=pages,entries
        self.page_rows,self.indexed=page_rows,indexed
        self.pending=[];self.pending_bytes=2;self.blocks=0;self.first=None

    def append(self,offset,bounds):
        row=[offset]
        if self.indexed:row.append(bounds)
        data=ghx.encode_json(row).encode("utf-8")
        extra=len(data)+bool(self.pending)
        if self.pending_bytes+extra>PAGE_BYTES_MAX:
            ghx.fail("page exceeds 8 MiB; choose fewer rows")
        if not self.pending:self.first=offset
        self.pending.append(data);self.pending_bytes+=extra;self.blocks+=1
        if len(self.pending)==self.page_rows:self.flush()

    def flush(self):
        if not self.pending:return
        raw=b"["+b",".join(self.pending)+b"]"
        stored,raw_len=encode_page(raw,self.indexed)
        self.entries.write(ENTRY.pack(self.pages.tell(),self.first,len(stored),raw_len,ghx.digest(stored)))
        self.pages.write(stored)
        self.pending.clear();self.pending_bytes=2;self.first=None

    def finish(self,out,chart,total,sections=None,group_width=0):
        if sections is not None and not self.compact_blocks:ghx.fail("section pages require compact blocks")
        if group_width and (not self.compact_blocks or group_width not in (16,64,256)):ghx.fail("invalid grouped spool layout")
        self.flush()
        block_end=out.tell()
        self.pages.seek(0)
        for data in iter(lambda:self.pages.read(1<<20),b""):out.write(data)
        directory=out.tell();h=hashlib.sha256()
        self.entries.seek(0)
        if group_width:
            from ghx_grouped import write_directory
            spool=self
            class Entries:
                page_count=(spool.blocks+spool.page_rows-1)//spool.page_rows
                def entry(self,i):
                    spool.entries.seek(i*ENTRY.size)
                    pos,first,stored_len,raw_len,checksum=ENTRY.unpack(ghx.exact_read(spool.entries,ENTRY.size))
                    return pos+block_end,first,stored_len,raw_len,checksum
            directory_digest=write_directory(Entries(),out,group_width)
        else:
            while True:
                entry=self.entries.read(ENTRY.size)
                if not entry:break
                pos,first,stored_len,raw_len,checksum=ENTRY.unpack(entry)
                entry=ENTRY.pack(pos+block_end,first,stored_len,raw_len,checksum)
                h.update(entry);out.write(entry)
            directory_digest=h.hexdigest()
        metadata={"chart":chart,"notes":total,"blocks":self.blocks,
            "page_rows":self.page_rows,"block_end":block_end,"directory":directory,
            "directory_sha256":directory_digest,"indexed":self.indexed}
        if self.models is not None:metadata["models"]=self.models
        if sections is not None:
            if ghx.sections_of(chart):ghx.fail("section-paged root notes must be empty")
            metadata.update(sections.finish(out))
        base_revision=7 if sections is not None and self.models is not None else 6 if sections is not None else 5 if self.models is not None else 4 if self.compact_blocks else 3
        if group_width:metadata.update(base_revision=base_revision,directory_groups=group_width)
        root=ghx.encode_json(metadata).encode("utf-8")
        if len(root)>ghx.manifest_budget():ghx.fail("root exceeds metadata budget")
        stored=envelope(root);offset=out.tell();out.write(stored)
        out.write(ghx.FOOTER.pack(b"GHP8" if group_width else b"GHP"+str(base_revision).encode("ascii"),offset,len(stored),ghx.digest(stored)))


def write_block(out,codec,rows,size,checksum,payload,compact=False):
    if compact:
        header=bytearray((codec,));put_var(header,rows);put_var(header,size);header+=checksum
    else:header=ghx.BLOCK.pack(b"BLK1",codec,b"\0"*3,rows,size,len(payload),checksum)
    out.write(header);out.write(payload)


def pack(source,destination,profile="auto",block_size=None,page_rows=256,indexed=True,
         max_notes=ghx.DEFAULT_LIMIT,adaptive=False,compact_blocks=False,section_rows=None,reuse_identical_blocks=True,
         *,raw_notes=False):
    """Stream a paged chart. raw_notes retains the validated UTF-8 note arrays."""
    if block_size is None:
        block_size = ghx.AUTO_BLOCK if profile in ghx.AUTOMATIC_LAYOUT else 1 << 20
    if profile not in ghx.PROFILES or type(block_size) is not int or not 1<=block_size<=ghx.MAX_BLOCK:
        ghx.fail("invalid compression settings")
    if type(page_rows) is not int or not 1<=page_rows<=PAGE_ROWS_MAX:
        ghx.fail("invalid page rows")
    if type(max_notes) is not int or not 0<=max_notes<2**64:
        ghx.fail("invalid note budget")
    ghx.distinct(source,destination);dest=Path(destination)
    if dest.exists() or dest.is_symlink():ghx.fail("destination exists")
    import validate_paged
    if section_rows is not None:
        if type(section_rows) is not int or not 1<=section_rows<=4096:ghx.fail("invalid section rows")
        compact_blocks=True
    with tempfile.TemporaryDirectory(prefix=".ghx-paged-pack-",dir=dest.parent) as tmp:
        candidate=Path(tmp)/"candidate.ghx"
        expected=hashlib.sha256();raw=bytearray();count=total=0
        bounds=ghx_index.Bounds()
        window=ghx_segment.WindowCache(lambda d:ghx.compress(d,profile),adaptive,reuse_identical_blocks)
        with open(source,encoding="utf-8",newline="" if raw_notes else None) as src,candidate.open("wb") as out, \
                tempfile.TemporaryFile(dir=tmp) as pages,tempfile.TemporaryFile(dir=tmp) as entries, \
                tempfile.TemporaryFile(dir=tmp) as section_pages,tempfile.TemporaryFile(dir=tmp) as section_entries:
            spool=PageSpool(pages,entries,page_rows,indexed,compact_blocks)
            section_spool=ghx_sections.SectionSpool(section_pages,section_entries,section_rows) if section_rows is not None else None
            out.write(ghx.HEADER.pack(b"GHX1",6 if section_spool is not None else 4 if compact_blocks else 3))
            def flush():
                nonlocal count,bounds
                if not count:return
                data=bytes(raw)
                parts=window.choose(data,count)
                for part,rows,codec,stored in parts:
                    entry=(bounds.values() if len(parts)==1 else ghx_segment.bounds(part,ghx.decode_json,ghx_index.Bounds)) if indexed else None
                    spool.append(out.tell(),entry)
                    write_block(out,codec,rows,len(part),ghx.digest(part),stored,compact_blocks)
                raw.clear();count=0;bounds=ghx_index.Bounds()
            def emit(section,note,original=None):
                nonlocal count,total
                if total>=max_notes:ghx.fail("note budget exceeded")
                payload=(original if raw_notes else ghx.encode_json(note)).encode("utf-8")
                if not 0<len(payload)<=ghx.MAX_NOTE or section>=2**32:ghx.fail("note or section exceeds limit")
                record=ghx.RECORD.pack(section,len(payload))+payload
                if raw and len(raw)+len(record)>block_size:flush()
                if indexed:bounds.add(note)
                raw.extend(record);expected.update(record);count+=1;total+=1
            chart=ghx.parse_chart(src,emit,section_spool.append if section_spool is not None else None,
                                 raw_notes=raw_notes)
            flush()
            spool.finish(out,chart,total,section_spool);out.flush();os.fsync(out.fileno())
        report=validate_paged.validate(candidate,max_notes)
        if report["actual_notes"]!=total or report["record_sha256"]!=expected.hexdigest():
            ghx.fail("independent record digest mismatch")
        with PagedReader(candidate) as reader:
            if ghx.encode_json(reader.root_chart)!=ghx.encode_json(chart):ghx.fail("root metadata mismatch")
            if section_spool is not None and (report["section_page_sha256"]!=section_spool.digest.hexdigest() or len(reader.sections)!=section_spool.count):
                ghx.fail("section metadata digest mismatch")
        os.link(candidate,dest)
    return total


def convert(source,destination,page_rows=256,max_notes=ghx.DEFAULT_LIMIT):
    """Convert revision 1/2 without recompressing any note block."""
    if type(page_rows) is not int or not 1<=page_rows<=PAGE_ROWS_MAX:
        ghx.fail("page rows must be 1..4096")
    ghx.distinct(source,destination)
    dest=Path(destination)
    if dest.exists() or dest.is_symlink():ghx.fail("destination exists")
    import validate_ghx
    import validate_paged
    with ghx.Reader(source) as reader:
        # Validate before trusting directory or bounds.
        n=validate_ghx.validate(source,max_notes)["actual_notes"]
        with tempfile.TemporaryDirectory(prefix=".ghx-paged-",dir=dest.parent) as tmp:
            candidate=Path(tmp)/"candidate.ghx"
            with candidate.open("wb") as out, tempfile.TemporaryFile() as directory:
                out.write(ghx.HEADER.pack(b"GHX1",3))
                reader.file.seek(8);left=reader.end-8
                original=hashlib.sha256()
                while left:
                    data=ghx.exact_read(reader.file,min(left,1<<20))
                    out.write(data);original.update(data);left-=len(data)
                h=hashlib.sha256()
                for i in range(0,len(reader.offsets),page_rows):
                    rows=[]
                    for j in range(i,min(i+page_rows,len(reader.offsets))):
                        row=[reader.offsets[j]]
                        if reader.temporal is not None:
                            row.append([str(x) for x in reader.temporal[j]])
                        rows.append(row)
                    raw=ghx.encode_json(rows).encode("utf-8")
                    if not 0<len(raw)<=PAGE_BYTES_MAX:
                        ghx.fail("page exceeds 8 MiB; choose fewer rows")
                    stored,raw_len=encode_page(raw,reader.temporal is not None)
                    entry=ENTRY.pack(out.tell(),rows[0][0],len(stored),raw_len,ghx.digest(stored))
                    directory.write(entry);h.update(entry);out.write(stored)
                directory_start=out.tell();directory.seek(0)
                for data in iter(lambda:directory.read(1<<20),b""):out.write(data)
                root=ghx.encode_json({"chart":reader.chart,"notes":n,"blocks":len(reader.offsets),
                    "page_rows":page_rows,"block_end":reader.end,"directory":directory_start,
                    "directory_sha256":h.hexdigest(),"indexed":reader.temporal is not None}).encode("utf-8")
                if len(root)>ghx.manifest_budget():ghx.fail("root exceeds metadata budget")
                stored=envelope(root);offset=out.tell();out.write(stored)
                out.write(ghx.FOOTER.pack(b"GHP3",offset,len(stored),ghx.digest(stored)))
                out.flush();os.fsync(out.fileno())
            if validate_paged.validate(candidate,max_notes)["actual_notes"]!=n:
                ghx.fail("paged validation count mismatch")
            with PagedReader(candidate) as result:
                if result.chart!=reader.chart or result.total!=n or len(result.offsets)!=len(reader.offsets):
                    ghx.fail("paged metadata mismatch")
                result.file.seek(8);reader.file.seek(8);left=reader.end-8
                copied=hashlib.sha256();current=hashlib.sha256()
                while left:
                    k=min(left,1<<20)
                    copied.update(ghx.exact_read(result.file,k));current.update(ghx.exact_read(reader.file,k));left-=k
                if copied.digest()!=original.digest() or current.digest()!=original.digest():
                    ghx.fail("source or copied block region changed")
            os.link(candidate,dest)
    return n


def reframe(source,destination,compact_blocks=True,page_rows=None,max_notes=ghx.DEFAULT_LIMIT):
    """Reframe a validated paged archive without recompressing note streams."""
    import validate_paged
    ghx.distinct(source,destination);dest=Path(destination)
    if dest.exists() or dest.is_symlink():ghx.fail("destination exists")
    report=validate_paged.validate(source,max_notes)
    with PagedReader(source) as reader,tempfile.TemporaryDirectory(prefix=".ghx-reframe-",dir=dest.parent) as tmp:
        if reader.revision in (5,6,7,8):ghx.fail("use restore for trained or section-paged archives; reframing would lose metadata")
        width=reader.page_rows if page_rows is None else page_rows
        if type(width) is not int or not 1<=width<=PAGE_ROWS_MAX:ghx.fail("invalid page rows")
        candidate=Path(tmp)/"candidate.ghx"
        with candidate.open("wb") as out,tempfile.TemporaryFile(dir=tmp) as pages,tempfile.TemporaryFile(dir=tmp) as entries:
            spool=PageSpool(pages,entries,width,reader.indexed,compact_blocks)
            out.write(ghx.HEADER.pack(b"GHX1",4 if compact_blocks else 3))
            for i in range(len(reader.offsets)):
                codec,count,size,checksum,payload=reader.block_payload(i)
                bounds=[str(x) for x in reader.temporal[i]] if reader.indexed else None
                spool.append(out.tell(),bounds)
                write_block(out,codec,count,size,checksum,payload,compact_blocks)
            spool.finish(out,reader.chart,reader.total)
            out.flush();os.fsync(out.fileno())
        result=validate_paged.validate(candidate,max_notes)
        if result["actual_notes"]!=report["actual_notes"] or result["record_sha256"]!=report["record_sha256"]:
            ghx.fail("reframed record digest mismatch")
        with PagedReader(candidate) as check:
            if check.chart!=reader.chart:ghx.fail("reframed metadata mismatch")
        os.link(candidate,dest)
    return report["actual_notes"]


def restore(source,destination,max_notes=ghx.DEFAULT_LIMIT,compressed_manifest=True):
    """Return to revision 1/2; this operation materializes the old directory."""
    import validate_paged
    import validate_ghx
    ghx.distinct(source,destination);dest=Path(destination)
    if dest.exists() or dest.is_symlink():ghx.fail("destination exists")
    source_report=validate_paged.validate(source,max_notes);n=source_report["actual_notes"]
    with PagedReader(source) as reader, tempfile.TemporaryDirectory(prefix=".ghx-unpage-",dir=dest.parent) as tmp:
        chart=reader.chart
        meta={"chart":chart,"notes":n,"blocks":[]}
        if reader.indexed:meta["temporal"]=[[str(x) for x in row] for row in reader.temporal]
        candidate=Path(tmp)/"candidate.ghx"
        with candidate.open("wb") as out:
            out.write(ghx.HEADER.pack(b"GHX1",2 if reader.indexed else 1))
            meta["blocks"]=[]
            for i in range(len(reader.offsets)):
                meta["blocks"].append(out.tell())
                codec,count,size,checksum,payload=reader.block_payload(i)
                if codec==27:
                    raw=reader.decode_payload(codec,payload,size)
                    codec,payload=min(((0,raw),(1,zlib.compress(raw,9))),key=lambda x:len(x[1]))
                write_block(out,codec,count,size,checksum,payload)
            ghx.write_manifest(out,ghx.encode_json(meta).encode("utf-8"),compressed_manifest)
            out.flush();os.fsync(out.fileno())
        if validate_ghx.validate(candidate,max_notes)["actual_notes"]!=n:ghx.fail("restore validation failed")
        ordered=hashlib.sha256()
        with ghx.Reader(candidate) as restored:
            if ghx.encode_json(restored.chart)!=ghx.encode_json(chart):
                ghx.fail("restore metadata mismatch")
            for i in range(len(restored.offsets)):
                codec,count,size,checksum,payload=restored.block_payload(i)
                raw=restored.decode_payload(codec,payload,size)
                if ghx.digest(raw)!=checksum:ghx.fail("restored block hash mismatch")
                ordered.update(raw)
        if ordered.hexdigest()!=source_report["record_sha256"]:ghx.fail("restored record digest mismatch")
        os.link(candidate,dest)
    return n


def optimize(source,destination,profile="absolute",block_sizes=(262144,1048576,4194304,8388608),
             page_targets=(0,64,256,1024),indexed=True,max_notes=ghx.DEFAULT_LIMIT,
             adaptive=False,compare_segments=False,compare_headers=False,section_targets=(),train=False,group_targets=()):
    """Compare complete validated archives with identical note and metadata semantics.
    0 selects a flat manifest (compressed only when smaller). Other targets
    select paged revision 3. An error aborts rather than silently dropping a candidate.
    """
    import validate_ghx
    import validate_paged
    sizes=tuple(block_sizes);widths=tuple(page_targets)
    if not 1<=len(sizes)<=16 or any(type(n) is not int or not 1<=n<=ghx.MAX_BLOCK for n in sizes):
        ghx.fail("invalid block targets")
    if not 1<=len(widths)<=8 or any(type(n) is not int or not 0<=n<=PAGE_ROWS_MAX for n in widths):
        ghx.fail("invalid layout targets")
    section_targets=tuple(section_targets)
    if len(section_targets)>8 or any(type(n) is not int or not 1<=n<=4096 for n in section_targets):ghx.fail("invalid section targets")
    section_targets=sorted(set(section_targets))
    group_targets=tuple(group_targets)
    if any(type(n) is not int or n not in (16,64,256) for n in group_targets):ghx.fail("invalid group targets")
    group_targets=sorted(set(group_targets))
    if (section_targets or train or group_targets) and not any(widths):ghx.fail("section/training/group search requires paged targets")
    sizes=sorted(set(sizes));widths=sorted(set(widths))
    ghx.distinct(source,destination);dest=Path(destination)
    if dest.exists() or dest.is_symlink():ghx.fail("destination exists")
    def fingerprint():
        h=hashlib.sha256()
        with open(source,"rb") as f:
            for data in iter(lambda:f.read(1<<20),b""):h.update(data)
        return h.digest()
    initial=fingerprint()
    with tempfile.TemporaryDirectory(prefix=".ghx-layout-",dir=dest.parent) as tmp:
        candidate=Path(tmp)/"candidate.ghx";winner=Path(tmp)/"winner.ghx"
        best=None;total=None;tested=0
        for size in sizes:
            for width in widths:
              for use_adaptive in ((False,True) if compare_segments else (adaptive,)):
                if width:
                    count=pack(source,candidate,profile,size,width,indexed,max_notes,use_adaptive)
                else:
                    count=ghx.pack(source,candidate,profile,size,indexed=indexed,
                                   compressed_manifest=True,max_notes=max_notes,adaptive=use_adaptive)
                    if ghx.verify(candidate,source,limit=max_notes)!=count or \
                       validate_ghx.validate(candidate,max_notes)["actual_notes"]!=count:
                        ghx.fail("flat candidate verification failed")
                if fingerprint()!=initial or (total is not None and count!=total):
                    ghx.fail("source changed during layout search")
                total=count;tested+=1
                # Compare compact framing of the same encoded streams without
                # re-running the expensive note compressor.
                alternatives=[(candidate,3 if width else 2 if indexed else 1,0)]
                if width and (compare_headers or train or group_targets):
                    compact=Path(tmp)/"compact.ghx"
                    if reframe(candidate,compact,True,max_notes=max_notes)!=count:
                        ghx.fail("compact candidate count mismatch")
                    alternatives.append((compact,4,0));tested+=1
                if width:
                    for section_width in section_targets:
                        section_path=Path(tmp)/f"section-{section_width}.ghx"
                        if pack(source,section_path,profile,size,width,indexed,max_notes,use_adaptive,True,section_width)!=count:
                            ghx.fail("section candidate count mismatch")
                        alternatives.append((section_path,6,section_width));tested+=1
                if train:
                    import train_models
                    for path,rev,section_width in list(alternatives):
                        if rev not in (4,6):continue
                        trained_path=Path(tmp)/f"trained-{rev}-{section_width}.ghx"
                        report=train_models.train(path,trained_path,max_notes,force=True)
                        if report["actual_notes"]!=count:ghx.fail("trained candidate count mismatch")
                        alternatives.append((trained_path,5 if rev==4 else 7,section_width));tested+=1
                if fingerprint()!=initial:ghx.fail("source changed during layout search")
                for path,revision,section_width in alternatives:
                    # Reframe every compact candidate, not merely the winner of the old search.
                    # Retain at most one grouped temporary at a time.
                    for group in group_targets if revision in (4,5,6,7) else ():
                        from ghx_grouped import reframe as group_reframe
                        grouped=Path(tmp)/"grouped.ghx"
                        report=group_reframe(path,grouped,(group,),max_notes,True)
                        if report["actual_notes"]!=count:ghx.fail("grouped candidate count mismatch")
                        tested+=1
                        key=(grouped.stat().st_size,size,width,use_adaptive,8,section_width,group,revision)
                        if best is None or key<best:
                            os.replace(grouped,winner);best=key
                        else:grouped.unlink()
                    key=(path.stat().st_size,size,width,use_adaptive,revision,section_width,0,revision)
                    if best is None or key<best:
                        os.replace(path,winner);best=key
                    else:path.unlink()
        count=(validate_paged.validate(winner,max_notes) if best[2] else
               validate_ghx.validate(winner,max_notes))["actual_notes"]
        if count!=total or fingerprint()!=initial:ghx.fail("final verification failed")
        os.link(winner,dest)
    return {"actual_notes":total,"bytes":best[0],"block_size":best[1],"page_rows":best[2],
            "revision":best[4],"section_rows":best[5],"directory_groups":best[6],"base_revision":best[7],"adaptive":best[3],"candidates":tested,"valid":True}


def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest="command",required=True)
    for name in ("pack","optimize","convert","reframe","restore","verify","inspect"):
        q=sub.add_parser(name);q.add_argument("source")
        if name in ("pack","optimize","convert","reframe","restore"):q.add_argument("destination")
        if name in ("pack","convert"):q.add_argument("--page-rows",type=int,default=256)
        if name=="reframe":
            q.add_argument("--legacy-blocks",action="store_true")
            q.add_argument("--page-rows",type=int)
        if name=="pack":
            q.add_argument("--compact-blocks",action="store_true")
            q.add_argument("--section-rows",type=int,help="experimental revision 6; page section metadata")
            q.add_argument("--profile",choices=ghx.PROFILES,default="auto",help=argparse.SUPPRESS)
            q.add_argument("--block-size",type=int)
            q.add_argument("--no-index",action="store_true")
        if name=="optimize":
            q.add_argument("--profile",choices=ghx.PROFILES,default="absolute")
            q.add_argument("--block-sizes",nargs="+",type=int,default=[262144,1048576,4194304,8388608])
            q.add_argument("--page-targets",nargs="+",type=int,default=[0,64,256,1024])
            q.add_argument("--no-index",action="store_true")
        if name in ("pack","optimize"):q.add_argument("--adaptive-blocks",action="store_true")
        if name=="optimize":
            q.add_argument("--optimize-segments",action="store_true")
            q.add_argument("--optimize-headers",action="store_true")
            q.add_argument("--section-targets",nargs="+",type=int,default=[])
            q.add_argument("--train-models",action="store_true")
            q.add_argument("--group-targets",nargs="+",type=int,default=[])
        if name!="inspect":q.add_argument("--max-notes",type=int,default=ghx.DEFAULT_LIMIT)
    a=p.parse_args()
    try:
        if a.command=="optimize" and a.adaptive_blocks and a.optimize_segments:ghx.fail("conflicting segmentation options")
        if a.command=="pack":print(json.dumps({"actual_notes":pack(a.source,a.destination,a.profile,a.block_size,a.page_rows,not a.no_index,a.max_notes,a.adaptive_blocks,a.compact_blocks,a.section_rows)}))
        elif a.command=="optimize":
            print(json.dumps(optimize(a.source,a.destination,a.profile,a.block_sizes,a.page_targets,not a.no_index,a.max_notes,a.adaptive_blocks,a.optimize_segments,a.optimize_headers,a.section_targets,a.train_models,a.group_targets)))
        elif a.command=="convert":print(json.dumps({"actual_notes":convert(a.source,a.destination,a.page_rows,a.max_notes)}))
        elif a.command=="reframe":print(json.dumps({"actual_notes":reframe(a.source,a.destination,not a.legacy_blocks,a.page_rows,a.max_notes)}))
        elif a.command=="restore":print(json.dumps({"actual_notes":restore(a.source,a.destination,a.max_notes)}))
        elif a.command=="verify":
            import validate_paged
            print(json.dumps(validate_paged.validate(a.source,a.max_notes)))
        else:
            with PagedReader(a.source) as r:
                print(json.dumps({"revision":r.revision,"base_revision":r.base_revision,"directory_groups":r.grouped.width if r.grouped else 0,"declared_notes":r.total,"blocks":len(r.offsets),"pages":r.page_count,
                                  "indexed":r.indexed,"sections":len(r.sections),"status":"root and directories checked; notes not verified"}))
    except (ValueError,OSError,EOFError,zlib.error,RecursionError) as e:
        p.exit(1,"GHX paged: "+str(e)+"\n")

if __name__=="__main__":main()
