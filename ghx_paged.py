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
import tempfile
import zlib

import ghx
import ghx_index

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
    def __init__(self,path,cache_pages=2):
        if type(cache_pages) is not int or not 1<=cache_pages<=16:
            ghx.fail("page cache must be 1..16")
        self.cache_pages=cache_pages
        self.cache=OrderedDict()
        super().__init__(path)

    def _open(self):
        f=self.file
        if ghx.HEADER.unpack(ghx.exact_read(f,8))!=(b"GHX1",3):
            ghx.fail("expected experimental revision 3")
        size=f.seek(0,os.SEEK_END)
        if size<60:ghx.fail("truncated paged archive")
        f.seek(size-52)
        tag,start,length,checksum=ghx.FOOTER.unpack(ghx.exact_read(f,52))
        if tag!=b"GHP3" or not 8<=start<=size-52 or not ROOT.size<length<=ghx.manifest_budget()+ROOT.size or start+length+52!=size:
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
        if type(root) is not dict or set(root)!=keys:ghx.fail("invalid paged root schema")
        self.chart=root["chart"];self.sections=ghx.sections_of(self.chart)
        self.total=root["notes"];self.block_count=root["blocks"];self.page_rows=root["page_rows"]
        self.end=root["block_end"];self.directory=root["directory"]
        self.indexed=root["indexed"]
        if any(type(x) is not int or not 0<=x<2**64 for x in
               (self.total,self.block_count,self.page_rows,self.end,self.directory)):
            ghx.fail("invalid paged integer")
        if not 1<=self.page_rows<=PAGE_ROWS_MAX or type(self.indexed) is not bool:
            ghx.fail("invalid paged layout")
        self.page_count=(self.block_count+self.page_rows-1)//self.page_rows
        if not 8<=self.end<=self.directory<=start or self.directory+self.page_count*ENTRY.size!=start:
            ghx.fail("invalid directory extent")
        if self.block_count>(self.end-8)//53 or self.block_count>self.total:
            ghx.fail("impossible block count")
        if not self.block_count and (self.end!=8 or self.total):
            ghx.fail("invalid empty archive")
        expected=root["directory_sha256"]
        if type(expected) is not str or len(expected)!=64:ghx.fail("invalid directory digest")
        # Authenticate the entire small fixed-record directory by streaming.
        # Keep no list of page entries in RAM.
        f.seek(self.directory);h=hashlib.sha256();next_page=self.end;previous=7
        for i in range(self.page_count):
            entry=ghx.exact_read(f,ENTRY.size);h.update(entry)
            pos,first,stored_len,raw_len,_=ENTRY.unpack(entry)
            if pos!=next_page or not 0<stored_len<=raw_len<=PAGE_BYTES_MAX or not previous<first<self.end:
                ghx.fail("invalid page entry")
            if i==0 and first!=8:ghx.fail("invalid first block")
            next_page+=stored_len;previous=first
        if next_page!=self.directory or h.hexdigest()!=expected:
            ghx.fail("directory extent or hash mismatch")
        self.revision=3;self.compressed_manifest=bool(mode)
        self.manifest=root
        self.offsets=Column(self,0)
        self.temporal=Column(self,1) if self.indexed else None

    def entry(self,i):
        self.file.seek(self.directory+i*ENTRY.size)
        return ENTRY.unpack(ghx.exact_read(self.file,ENTRY.size))

    def page(self,i):
        if i in self.cache:
            self.cache.move_to_end(i);return self.cache[i]
        pos,first,stored_len,raw_len,checksum=self.entry(i)
        self.file.seek(pos);stored=ghx.exact_read(self.file,stored_len)
        if ghx.digest(stored)!=checksum:ghx.fail("page hash mismatch")
        rows=ghx.decode_json(expand(stored,raw_len,stored_len<raw_len))
        count=min(self.page_rows,self.block_count-i*self.page_rows)
        ceiling=self.entry(i+1)[1] if i+1<self.page_count else self.end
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
                    packed=zlib.compress(raw,9)
                    stored=packed if len(packed)<len(raw) else raw
                    entry=ENTRY.pack(out.tell(),rows[0][0],len(stored),len(raw),ghx.digest(stored))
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


def restore(source,destination,max_notes=ghx.DEFAULT_LIMIT,compressed_manifest=True):
    """Return to revision 1/2; this operation materializes the old directory."""
    import validate_paged
    import validate_ghx
    ghx.distinct(source,destination);dest=Path(destination)
    if dest.exists() or dest.is_symlink():ghx.fail("destination exists")
    n=validate_paged.validate(source,max_notes)["actual_notes"]
    with PagedReader(source) as reader, tempfile.TemporaryDirectory(prefix=".ghx-unpage-",dir=dest.parent) as tmp:
        meta={"chart":reader.chart,"notes":n,"blocks":list(reader.offsets)}
        if reader.indexed:meta["temporal"]=[[str(x) for x in row] for row in reader.temporal]
        raw=ghx.encode_json(meta).encode("utf-8")
        candidate=Path(tmp)/"candidate.ghx"
        with candidate.open("wb") as out:
            out.write(ghx.HEADER.pack(b"GHX1",2 if reader.indexed else 1))
            reader.file.seek(8);left=reader.end-8
            while left:
                data=ghx.exact_read(reader.file,min(left,1<<20));out.write(data);left-=len(data)
            ghx.write_manifest(out,raw,compressed_manifest)
            out.flush();os.fsync(out.fileno())
        if validate_ghx.validate(candidate,max_notes)["actual_notes"]!=n:ghx.fail("restore validation failed")
        os.link(candidate,dest)
    return n


def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest="command",required=True)
    for name in ("convert","restore","verify","inspect"):
        q=sub.add_parser(name);q.add_argument("source")
        if name in ("convert","restore"):q.add_argument("destination")
        if name=="convert":q.add_argument("--page-rows",type=int,default=256)
        if name!="inspect":q.add_argument("--max-notes",type=int,default=ghx.DEFAULT_LIMIT)
    a=p.parse_args()
    try:
        if a.command=="convert":print(json.dumps({"actual_notes":convert(a.source,a.destination,a.page_rows,a.max_notes)}))
        elif a.command=="restore":print(json.dumps({"actual_notes":restore(a.source,a.destination,a.max_notes)}))
        elif a.command=="verify":
            import validate_paged
            print(json.dumps(validate_paged.validate(a.source,a.max_notes)))
        else:
            with PagedReader(a.source) as r:
                print(json.dumps({"declared_notes":r.total,"blocks":len(r.offsets),"pages":r.page_count,
                                  "indexed":r.indexed,"status":"root and directory checked; notes not verified"}))
    except (ValueError,OSError,EOFError,zlib.error,RecursionError) as e:
        p.exit(1,"GHX paged: "+str(e)+"\n")

if __name__=="__main__":main()
