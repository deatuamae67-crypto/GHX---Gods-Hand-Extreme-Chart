"""GHO1 research sidecar: bounded global ordinal lookup for existing GHX.

No change to the archive, note representation or production reader dispatch.
A verified immutable pair supports bounded lookup, including variable-size blocks.
"""
from array import array
import hashlib
import os
from pathlib import Path
import struct
import ghx
import ghx_paged as paged
import validate_paged

MAGIC=b"GHO1"
STRIDES=(256,1024,4096)
HEADER=struct.Struct("<4sIQQQ32s32s")
ENTRY=struct.Struct("<QQ") # block ordinal, first note ordinal in that block
DIGEST=32
CHUNK=1<<20

def require(ok,msg):
    if not ok:raise ValueError(msg)

def signature(st):
    return st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns

def fingerprint(f):
    h=hashlib.sha256();f.seek(0)
    while True:
        chunk=f.read(CHUNK)
        if not chunk:break
        h.update(chunk)
    return h.digest()

def count_only(reader,i):
    """Read the physical block header, not its compressed payload."""
    require(0<=i<reader.block_count,"block ordinal")
    f=reader.file;start=reader.offsets[i]
    end=reader.offsets[i+1] if i+1<reader.block_count else reader.end
    require(8<=start<end<=reader.end,"block extent")
    f.seek(start)
    if reader.revision>=4:
        require(end-start>=36,"short compact block")
        ghx.exact_read(f,1)
        def var():
            value=0
            for j in range(4):
                require(f.tell()<end-32,"short compact integer")
                b=ghx.exact_read(f,1)[0];value|=(b&127)<<(7*j)
                if b<128:
                    require(not j or b!=0,"noncanonical compact integer")
                    return value
            raise ValueError("oversized compact integer")
        count=var();size=var()
        ghx.exact_read(f,32);stored=end-f.tell()
    else:
        magic,codec,reserved,count,size,stored,digest=ghx.BLOCK.unpack(ghx.exact_read(f,ghx.BLOCK.size))
        require(magic==b"BLK1" and reserved==b"\0"*3 and start+ghx.BLOCK.size+stored==end,"legacy block extent")
    require(0<size<=ghx.MAX_BLOCK and 0<stored<=ghx.MAX_BLOCK and 0<count<=size//ghx.RECORD.size,"block counters")
    return count

def points(reader,stride):
    """One explicit locator per nonempty fixed-note interval."""
    require(stride in STRIDES,"invalid ordinal stride")
    first=next_ordinal=0
    for block in range(reader.block_count):
        n=count_only(reader,block);end=first+n
        require(end<=reader.total,"ordinal total overflow")
        while next_ordinal<end:
            require(next_ordinal>=first,"ordinal coverage gap")
            yield ENTRY.pack(block,first)
            next_ordinal+=stride
        first=end
    require(first==reader.total,"ordinal source count mismatch")

def validated_source(path,reader,budget):
    before=signature(os.fstat(reader.file.fileno()))
    require(before==signature(os.stat(path)),"archive identity changed")
    report=validate_paged.validate(path,budget)
    digest=fingerprint(reader.file)
    require(before==signature(os.fstat(reader.file.fileno()))==signature(os.stat(path)),"archive changed during verification")
    require(report["actual_notes"]==reader.total,"archive count mismatch")
    return before,digest,bytes.fromhex(report["record_sha256"])

def build(archive,destination,stride=1024,max_notes=ghx.DEFAULT_LIMIT):
    require(type(stride) is int and stride in STRIDES,"invalid ordinal stride")
    ghx.distinct(archive,destination)
    with paged.PagedReader(archive) as reader:
        before,digest,records=validated_source(archive,reader,max_notes)
        expected=(reader.total+stride-1)//stride
        with ghx.atomic_output(destination) as out:
            out.write(HEADER.pack(MAGIC,stride,reader.total,reader.block_count,before[2],digest,records))
            h=hashlib.sha256();count=0
            for entry in points(reader,stride):
                out.write(entry);h.update(entry);count+=1
            require(count==expected,"ordinal index count")
            out.write(h.digest())
            require(before==signature(os.fstat(reader.file.fileno()))==signature(os.stat(archive)),"archive changed during build")
        return dict(notes=reader.total,blocks=reader.block_count,stride=stride,
                    index_entries=count,index_bytes=HEADER.size+count*ENTRY.size+DIGEST,
                    archive_sha256=digest.hex(),record_sha256=records.hex())

class View:
    """Full verification on open. Subsequent queries assume immutable files.

    File descriptors remain open; metadata checks detect ordinary changes.
    Not a cryptographic signature or concurrent-writer synchronization.
    """
    def __init__(self,archive,index,max_notes=ghx.DEFAULT_LIMIT):
        self.reader=paged.PagedReader(archive)
        self.index=None
        try:
            self.index=open(index,"rb")
            self.index_signature=signature(os.fstat(self.index.fileno()))
            magic,self.stride,self.total,self.blocks,source_size,source_hash,self.record_hash=HEADER.unpack(ghx.exact_read(self.index,HEADER.size))
            require(magic==MAGIC and self.stride in STRIDES,"invalid ordinal index header")
            require(self.total==self.reader.total and self.blocks==self.reader.block_count,"ordinal index source counters")
            self.entries=(self.total+self.stride-1)//self.stride
            require(self.index_signature[2]==HEADER.size+self.entries*ENTRY.size+DIGEST,"ordinal index extent")
            self.source_signature,digest,records=validated_source(archive,self.reader,max_notes)
            require(source_size==self.source_signature[2] and source_hash==digest and self.record_hash==records,"ordinal index source binding")
            h=hashlib.sha256();count=0
            for expected in points(self.reader,self.stride):
                actual=ghx.exact_read(self.index,ENTRY.size);h.update(actual)
                require(actual==expected,"ordinal locator mismatch")
                count+=1
            require(count==self.entries and ghx.exact_read(self.index,DIGEST)==h.digest(),"ordinal index digest")
            require(not self.index.read(1),"trailing ordinal index bytes")
            self._stable()
            self.cached=None
        except BaseException:
            self.close()
            raise
    def close(self):
        if self.index is not None:self.index.close()
        self.reader.file.close()
    def __enter__(self):return self
    def __exit__(self,*args):self.close()
    def _stable(self):
        require(signature(os.fstat(self.reader.file.fileno()))==self.source_signature and
                signature(os.fstat(self.index.fileno()))==self.index_signature,"verified source or index changed")
    def _locate(self,i):
        bucket=i//self.stride
        self.index.seek(HEADER.size+bucket*ENTRY.size)
        block,first=ENTRY.unpack(ghx.exact_read(self.index,ENTRY.size))
        require(block<self.blocks and first<=bucket*self.stride<=i,"invalid ordinal locator")
        # Every physical block is nonempty. The first block contains
        # the bucket start, hence at most stride blocks are examined.
        for steps in range(1,self.stride+1):
            n=count_only(self.reader,block)
            if i<first+n:return block,first,n,steps
            first+=n;block+=1
            require(block<self.blocks,"ordinal locator overflow")
        raise ValueError("ordinal scan bound exceeded")
    def locate(self,i):
        if type(i) is not int or not 0<=i<self.total:raise IndexError("note ordinal")
        self._stable();result=self._locate(i);self._stable()
        return result
    def record_at(self,i):
        if type(i) is not int or not 0<=i<self.total:raise IndexError("note ordinal")
        self._stable()
        cached=self.cached
        if cached is None or not cached[0]<=i<cached[0]+len(cached[1]):
            block,first,count,_=self._locate(i)
            codec,n,size,digest,payload=self.reader.block_payload(block)
            require(n==count,"ordinal block count changed")
            raw=self.reader.decode_payload(codec,payload,size)
            require(len(raw)==size and ghx.digest(raw)==digest,"ordinal block digest")
            offsets=array("I");pos=0
            for _ in range(count):
                require(pos+ghx.RECORD.size<=len(raw),"short ordinal record")
                section,length=ghx.RECORD.unpack_from(raw,pos)
                require(0<length<=ghx.MAX_NOTE and pos+ghx.RECORD.size+length<=len(raw),"ordinal record extent")
                offsets.append(pos);pos+=ghx.RECORD.size+length
            require(pos==len(raw),"trailing ordinal record data")
            cached=(first,offsets,raw);self.cached=cached
        first,offsets,raw=cached
        pos=offsets[i-first];section,length=ghx.RECORD.unpack_from(raw,pos)
        result=section,raw[pos+ghx.RECORD.size:pos+ghx.RECORD.size+length]
        self._stable();return result
