"""Experimental revision 6 section pages. No note data or generators here."""
from collections import OrderedDict
from collections.abc import Sequence
import hashlib
import struct
import zlib
import ghx

ENTRY=struct.Struct("<QII32s")
MAX_PAGE=8<<20
KEYS={"section_count","section_rows","section_start","section_directory","section_directory_sha256"}

def check_section(value):
    if type(value) is not dict or ("sectionNotes" in value and value["sectionNotes"]!=[]):
        ghx.fail("invalid section skeleton")

class SectionSpool:
    def __init__(self,pages,entries,rows):
        if type(rows) is not int or not 1<=rows<=4096:ghx.fail("invalid section page rows")
        self.pages,self.entries,self.rows=pages,entries,rows
        self.count=0;self.pending=[];self.pending_bytes=2;self.digest=hashlib.sha256()

    def append(self,index,value):
        if index!=self.count or index>=2**32:ghx.fail("section ordinal exceeds limit")
        check_section(value)
        data=ghx.encode_json(value).encode()
        extra=len(data)+bool(self.pending)
        if self.pending_bytes+extra>MAX_PAGE:ghx.fail("section page exceeds 8 MiB; choose fewer section rows")
        self.pending.append(data);self.pending_bytes+=extra;self.count+=1
        if len(self.pending)==self.rows:self.flush()

    def flush(self):
        if not self.pending:return
        raw=b"["+b",".join(self.pending)+b"]"
        self.digest.update(struct.pack("<Q",len(raw)));self.digest.update(raw)
        packed=zlib.compress(raw,9)
        stored=packed if len(packed)<len(raw) else raw
        self.entries.write(ENTRY.pack(self.pages.tell(),len(stored),len(raw),ghx.digest(stored)))
        self.pages.write(stored)
        self.pending.clear();self.pending_bytes=2

    def finish(self,out):
        self.flush()
        start=out.tell();self.pages.seek(0)
        for data in iter(lambda:self.pages.read(1<<20),b""):out.write(data)
        directory=out.tell();self.entries.seek(0);h=hashlib.sha256()
        for data in iter(lambda:self.entries.read(ENTRY.size),b""):
            offset,stored,raw,checksum=ENTRY.unpack(data)
            entry=ENTRY.pack(start+offset,stored,raw,checksum)
            h.update(entry);out.write(entry)
        return {"section_count":self.count,"section_rows":self.rows,"section_start":start,
                "section_directory":directory,"section_directory_sha256":h.hexdigest()}

class Sections(Sequence):
    def __init__(self,file,root,root_start,block_directory_end,cache_pages=2,trust_directory=False):
        self.file=file;self.cache_pages=cache_pages;self.cache=OrderedDict()
        self.count,self.rows,self.start,self.directory=(root[k] for k in ("section_count","section_rows","section_start","section_directory"))
        if any(type(x) is not int for x in (self.count,self.rows,self.start,self.directory)) or not (
            0<=self.count<=2**32 and 1<=self.rows<=4096 and block_directory_end==self.start<=self.directory<=root_start):
            ghx.fail("invalid section directory bounds")
        self.pages=(self.count+self.rows-1)//self.rows
        if self.directory+self.pages*ENTRY.size!=root_start:ghx.fail("invalid section directory extent")
        expected=root["section_directory_sha256"]
        if not trust_directory:
            self.file.seek(self.directory);h=hashlib.sha256();pos=self.start
            for _ in range(self.pages):
                data=ghx.exact_read(self.file,ENTRY.size);h.update(data)
                offset,stored,raw,_=ENTRY.unpack(data)
                if offset!=pos or not 0<stored<=raw<=MAX_PAGE or stored>self.directory-pos:
                    ghx.fail("invalid section page entry")
                pos+=stored
            if pos!=self.directory or h.hexdigest()!=expected:ghx.fail("section directory hash or extent mismatch")

    def __len__(self):return self.count

    def page(self,i):
        if not 0<=i<self.pages:raise IndexError(i)
        if i in self.cache:
            self.cache.move_to_end(i);return self.cache[i]
        self.file.seek(self.directory+i*ENTRY.size)
        pos,n,raw_n,checksum=ENTRY.unpack(ghx.exact_read(self.file,ENTRY.size))
        if not (self.start<=pos<=self.directory and 0<n<=raw_n<=MAX_PAGE and n<=self.directory-pos):ghx.fail("invalid section page entry")
        self.file.seek(pos);data=ghx.exact_read(self.file,n)
        if ghx.digest(data)!=checksum:ghx.fail("section page hash mismatch")
        if n<raw_n:
            d=zlib.decompressobj();raw=d.decompress(data,raw_n+1)
            if len(raw)!=raw_n or not d.eof or d.unused_data or d.unconsumed_tail:ghx.fail("invalid section compression")
        else:raw=data
        values=ghx.decode_json(raw)
        if type(values) is not list or len(values)!=min(self.rows,self.count-i*self.rows):
            ghx.fail("invalid section page row count")
        for value in values:check_section(value)
        self.cache[i]=values
        if len(self.cache)>self.cache_pages:self.cache.popitem(last=False)
        return values

    def __getitem__(self,i):
        if not isinstance(i,int):raise TypeError("section index requires integer")
        if i<0:i+=self.count
        if not 0<=i<self.count:raise IndexError(i)
        p,j=divmod(i,self.rows);return self.page(p)[j]


class SectionCopy:
    """Relocate already validated section pages without re-encoding JSON.
    The input must remain immutable. The new archive is fully revalidated.
    """
    def __init__(self,sections):
        self.sections=sections

    def finish(self,out):
        r=self.sections;start=out.tell();f=r.file
        f.seek(r.start);left=r.directory-r.start
        while left:
            data=ghx.exact_read(f,min(left,1<<20));out.write(data);left-=len(data)
        directory=out.tell();h=hashlib.sha256()
        for i in range(r.pages):
            f.seek(r.directory+i*ENTRY.size)
            offset,stored,raw,checksum=ENTRY.unpack(ghx.exact_read(f,ENTRY.size))
            entry=ENTRY.pack(start+(offset-r.start),stored,raw,checksum)
            h.update(entry);out.write(entry)
        return {"section_count":r.count,"section_rows":r.rows,"section_start":start,
                "section_directory":directory,"section_directory_sha256":h.hexdigest()}
