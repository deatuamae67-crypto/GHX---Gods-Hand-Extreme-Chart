"""GHXO v1: optional experimental embedded GHO2 ordinal index.

Exact original GHX prefix + exact GHO2 + fixed trailer. Reads the
embedded index and logical GHX prefix in place. Not a new GHX revision.
"""
import hashlib
import os
from pathlib import Path
import struct
import tempfile
import ghx
import ghx_paged as paged
import validate_paged
import ordinal_index_research as old
import compressed_ordinal_index_research as compressed

TRAILER=struct.Struct("<4sIQQ")
MAGIC=b"GHXO"
VERSION=1
require=old.require

def extent(path):
    size=Path(path).stat().st_size
    require(size>=60+compressed.HEADER.size+old.DIGEST+8+TRAILER.size,"short embedded ordinal archive")
    with open(path,"rb") as f:
        f.seek(size-TRAILER.size)
        tag,version,a,n=TRAILER.unpack(ghx.exact_read(f,TRAILER.size))
    require(tag==MAGIC and version==VERSION and a>=60 and n>=compressed.HEADER.size+old.DIGEST+8
            and a+n+TRAILER.size==size,"invalid embedded ordinal trailer")
    return a,n

class Slice:
    """Read-only, bounded relative-offset view over an independent descriptor."""
    def __init__(self,path,start,size):
        self.file=open(path,"rb");self.start=start;self.size=size;self.pos=0
        try:
            require(0<=start and 0<=size and start+size<=os.fstat(self.file.fileno()).st_size,"slice bounds")
        except BaseException:
            self.file.close();raise
    def fileno(self):return self.file.fileno()
    def close(self):self.file.close()
    def seek(self,pos):
        require(type(pos) is int and 0<=pos<=self.size,"slice seek bounds")
        self.pos=pos;return pos
    def read(self,n):
        require(type(n) is int and n>=0,"slice read bounds")
        self.file.seek(self.start+self.pos)
        data=self.file.read(min(n,self.size-self.pos));self.pos+=len(data)
        return data

def prefix_hash(f,n):
    h=hashlib.sha256();f.seek(0)
    while n:
        data=ghx.exact_read(f,min(n,old.CHUNK));h.update(data);n-=len(data)
    return h.digest()

def copy_slice(path,out,start,n):
    with SliceContext(path,start,n) as src:
        while n:
            data=ghx.exact_read(src,min(n,old.CHUNK));out.write(data);n-=len(data)

class SliceContext(Slice):
    def __enter__(self):return self
    def __exit__(self,*args):self.close()

class View(compressed.View):
    """Fully verify on open; query compressed source and index in place."""
    def __init__(self,path,max_notes=ghx.DEFAULT_LIMIT):
        before=old.signature(os.stat(path))
        a,n=extent(path)
        self.reader=paged.PagedReader(path,logical_size=a)
        self.index=None
        try:
            self.index=Slice(path,a,n)
            self.source_signature=old.signature(os.fstat(self.reader.file.fileno()))
            self.index_signature=old.signature(os.fstat(self.index.fileno()))
            require(before==self.source_signature==self.index_signature==old.signature(os.stat(path)),
                    "embedded ordinal source identity")
            magic,self.stride,self.total,self.blocks,source_size,source_hash,self.record_hash=compressed.HEADER.unpack(
                ghx.exact_read(self.index,compressed.HEADER.size))
            require(magic==compressed.MAGIC and self.stride in old.STRIDES,"invalid embedded index header")
            require(source_size==a and self.total==self.reader.total and self.blocks==self.reader.block_count,"embedded ordinal source counters")
            self.entries=(self.total+self.stride-1)//self.stride
            self.pages=(self.entries+compressed.PAGE_ROWS-1)//compressed.PAGE_ROWS
            self.directory=n-old.DIGEST-(self.pages+1)*compressed.U64.size
            require(self.directory>=compressed.HEADER.size,"embedded locator directory extent")
            report=validate_paged.validate(path,max_notes,logical_size=a)
            digest=prefix_hash(self.reader.file,a)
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
            require(before==old.signature(os.stat(path)),"embedded source changed during verification")
            self.cached=None;self.page_cache=None
        except BaseException:
            self.close();raise

def embed(archive,destination,stride=1024,max_notes=ghx.DEFAULT_LIMIT):
    dest=Path(destination);ghx.distinct(archive,dest)
    require(not dest.exists() and not dest.is_symlink(),"destination exists")
    before=old.signature(os.stat(archive))
    with tempfile.TemporaryDirectory(prefix=".ghxo-",dir=dest.parent) as tmp:
        index=Path(tmp)/"ordinal.ghoi";candidate=Path(tmp)/"embedded.ghx"
        report=compressed.build(archive,index,stride,max_notes)
        a=before[2];n=index.stat().st_size
        require(before==old.signature(os.stat(archive)),"source changed before embedding")
        with candidate.open("wb") as out:
            copy_slice(archive,out,0,a);copy_slice(index,out,0,n)
            out.write(TRAILER.pack(MAGIC,VERSION,a,n));out.flush();os.fsync(out.fileno())
        with View(candidate,max_notes) as view:
            require(view.archive_hash.hex()==report["archive_sha256"] and view.record_hash.hex()==report["record_sha256"],
                    "embedded source digest mismatch")
        require(before==old.signature(os.stat(archive)),"source changed during embedding")
        os.link(candidate,dest)
    return dict(report,archive_bytes=a,embedded_bytes=a+n+TRAILER.size,trailer_bytes=TRAILER.size)

def extract(path,destination,max_notes=ghx.DEFAULT_LIMIT):
    dest=Path(destination);ghx.distinct(path,dest)
    require(not dest.exists() and not dest.is_symlink(),"destination exists")
    with View(path,max_notes) as view, tempfile.TemporaryDirectory(prefix=".ghxo-extract-",dir=dest.parent) as tmp:
        candidate=Path(tmp)/"original.ghx"
        with candidate.open("wb") as out:
            copy_slice(path,out,0,view.archive_size);out.flush();os.fsync(out.fileno())
        with candidate.open("rb") as f:
            require(prefix_hash(f,view.archive_size)==view.archive_hash,"extracted prefix differs")
        report=validate_paged.validate(candidate,max_notes)
        require(report["record_sha256"]==view.record_hash.hex(),"extracted record digest")
        view._stable();require(old.signature(os.stat(path))==view.source_signature,"embedded path changed")
        os.link(candidate,dest)
        return report
