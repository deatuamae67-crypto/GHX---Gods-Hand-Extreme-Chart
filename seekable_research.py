"""Experimental GXS0 seekable byte envelope, NOT a GHX revision.

Every logical GHX byte exists in a bounded independently decoded chunk.
No chart-level repetition or note-count instructions.
"""
import hashlib
import io
import os
from pathlib import Path
import struct
import tempfile
import ghx
import ghx_paged as paged
import redundancy_research as r

HEADER=struct.Struct("<4sIQ")
ENTRY=struct.Struct("<QBII32s")
FOOTER=struct.Struct("<4sQQ32s32s")
WIDTHS=r.WIDTHS

class ByteReader:
    """Read-only file-like access, one chunk cache, full directory scan."""
    def __init__(self,path,max_bytes):
        self.file=open(path,"rb")
        try:self._open(max_bytes)
        except BaseException:self.file.close();raise
    def _open(self,max_bytes):
        if type(max_bytes) is not int or not 0<=max_bytes<2**63:raise ValueError("invalid byte budget")
        f=self.file;physical=f.seek(0,2);f.seek(0)
        if physical<HEADER.size+FOOTER.size:raise ValueError("truncated envelope")
        tag,self.width,self.size=HEADER.unpack(ghx.exact_read(f,HEADER.size))
        if tag!=b"GXS0" or self.width not in WIDTHS or not 0<self.size<=max_bytes:raise ValueError("invalid envelope header or budget")
        f.seek(physical-FOOTER.size)
        tag,self.directory,self.count,digest,self.original=FOOTER.unpack(ghx.exact_read(f,FOOTER.size))
        if tag!=b"GXSE" or self.count!=(self.size+self.width-1)//self.width or not HEADER.size<=self.directory<=physical-FOOTER.size or self.directory+self.count*ENTRY.size+FOOTER.size!=physical:
            raise ValueError("invalid envelope directory")
        h=hashlib.sha256();pos=HEADER.size;f.seek(self.directory)
        for i in range(self.count):
            data=ghx.exact_read(f,ENTRY.size);h.update(data)
            offset,codec,n,stored,_=ENTRY.unpack(data)
            if offset!=pos or codec not in r.CODECS or n!=min(self.width,self.size-i*self.width) or not 0<stored<=n or stored>self.directory-pos:
                raise ValueError("invalid chunk entry")
            pos+=stored
        if pos!=self.directory or h.digest()!=digest:raise ValueError("invalid directory hash or extent")
        self.pos=0;self.cached=-1;self.data=b"";self.decoded_chunks=0;self.decoded_bytes=0
    def __enter__(self):return self
    def __exit__(self,*args):self.close()
    def close(self):self.file.close()
    def tell(self):return self.pos
    def seek(self,offset,whence=0):
        if self.file.closed:raise ValueError("closed stream")
        if type(offset) is not int or whence not in (0,1,2):raise ValueError("invalid seek")
        pos=(0 if whence==0 else self.pos if whence==1 else self.size)+offset
        if not 0<=pos<2**63:raise ValueError("invalid logical offset")
        self.pos=pos;return pos
    def chunk(self,i):
        if not 0<=i<self.count:raise ValueError("invalid chunk index")
        if i!=self.cached:
            f=self.file;f.seek(self.directory+i*ENTRY.size)
            pos,codec,n,stored,digest=ENTRY.unpack(ghx.exact_read(f,ENTRY.size))
            if codec not in r.CODECS or n!=min(self.width,self.size-i*self.width) or not HEADER.size<=pos<=self.directory or not 0<stored<=n or stored>self.directory-pos:
                raise ValueError("invalid chunk entry")
            f.seek(pos);raw=r.decode(codec,ghx.exact_read(f,stored),n)
            if ghx.digest(raw)!=digest:raise ValueError("chunk hash mismatch")
            self.cached=i;self.data=raw;self.decoded_chunks+=1;self.decoded_bytes+=len(raw)
        return self.data
    def read(self,n=-1):
        if self.file.closed:raise ValueError("closed stream")
        if type(n) is not int or n<0:raise ValueError("bounded read length required")
        n=min(n,max(0,self.size-self.pos))
        if n>ghx.manifest_budget()+64:raise ValueError("logical read exceeds budget")
        result=bytearray()
        while n:
            i,j=divmod(self.pos,self.width);raw=self.chunk(i);k=min(n,len(raw)-j)
            result.extend(raw[j:j+k]);self.pos+=k;n-=k
        return bytes(result)
    def verify(self,emit=None):
        h=hashlib.sha256()
        for i in range(self.count):
            raw=self.chunk(i);h.update(raw)
            if emit is not None:emit(raw)
        if h.digest()!=self.original:raise ValueError("whole-source hash mismatch")
        return h.hexdigest()

class FlatReader(ghx.Reader):
    def __init__(self,stream):
        self.file=stream
        try:self._open()
        except BaseException:stream.close();raise

class PagedReader(paged.PagedReader):
    def __init__(self,stream):
        from collections import OrderedDict
        self.cache_pages=2;self.logical_size=None;self.trust_directory=False
        self.cache=OrderedDict();self.file=stream
        try:self._open()
        except BaseException:stream.close();raise

def reader(stream):
    stream.seek(0);tag,rev=ghx.HEADER.unpack(ghx.exact_read(stream,8));stream.seek(0)
    if tag!=b"GHX1" or not 1<=rev<=8:raise ValueError("expected ordinary GHX")
    return PagedReader(stream) if rev>=3 else FlatReader(stream)

def pack(source,destination,width):
    source=Path(source);dest=Path(destination);ghx.distinct(source,dest)
    if dest.exists() or dest.is_symlink():raise ValueError("destination exists")
    size=source.stat().st_size
    if type(width) is not int or width not in WIDTHS or not 0<size<2**63:raise ValueError("invalid envelope settings")
    with tempfile.TemporaryDirectory(prefix=".gxs-",dir=dest.parent) as tmp:
        target=Path(tmp)/"candidate";h=hashlib.sha256();dh=hashlib.sha256();count=seen=0
        with source.open("rb") as src,target.open("wb") as out,tempfile.TemporaryFile(dir=tmp) as entries:
            out.write(HEADER.pack(b"GXS0",width,size))
            while seen<size:
                raw=ghx.exact_read(src,min(width,size-seen));codec,data=r.choose(raw)
                if r.decode(codec,data,len(raw))!=raw:raise ValueError("envelope codec mismatch")
                entry=ENTRY.pack(out.tell(),codec,len(raw),len(data),ghx.digest(raw))
                entries.write(entry);dh.update(entry);out.write(data)
                h.update(raw);count+=1;seen+=len(raw)
            if src.read(1):raise ValueError("source grew")
            directory=out.tell();entries.seek(0)
            for data in iter(lambda:entries.read(1<<20),b""):out.write(data)
            out.write(FOOTER.pack(b"GXSE",directory,count,dh.digest(),h.digest()))
            out.flush();os.fsync(out.fileno())
        with ByteReader(target,size) as check:
            if check.verify()!=h.hexdigest() or r.file_digest(source)!=h.hexdigest():raise ValueError("envelope mismatch")
        os.link(target,dest)
    return {"bytes":dest.stat().st_size,"source_bytes":size,"chunks":count,"source_sha256":h.hexdigest(),"verified":True}

def restore(source,destination,max_bytes):
    dest=Path(destination);ghx.distinct(source,dest)
    if dest.exists() or dest.is_symlink():raise ValueError("destination exists")
    with tempfile.TemporaryDirectory(prefix=".gxs-restore-",dir=dest.parent) as tmp:
        target=Path(tmp)/"restored"
        with ByteReader(source,max_bytes) as stream,target.open("wb") as out:
            digest=stream.verify(out.write);out.flush();os.fsync(out.fileno())
        if r.file_digest(target)!=digest:raise ValueError("restored bytes mismatch")
        os.link(target,dest)
    return digest
