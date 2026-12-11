"""GHO2 research: independently compressed fixed-size ordinal-index pages.

Preserves all GHO1 locators exactly. Only auxiliary metadata is compressed.
The source GHX is unchanged. No production dispatch.
"""
import hashlib
import os
import struct
import tempfile
import zlib
import ghx
import ghx_paged as paged
import ordinal_index_research as old

MAGIC=b"GHO2"
HEADER=old.HEADER
ENTRY=old.ENTRY
PAGE_ROWS=256
U64=struct.Struct("<Q")
AFFINE=struct.Struct("<QQQQ")
LIMIT=(1<<64)-1
require=old.require

def put_var(out,n):
    require(0<=n<=LIMIT,"locator delta extent")
    while n>=128:out.append((n&127)|128);n>>=7
    out.append(n)

def delta_body(rows):
    out=bytearray();a=b=0
    for x,y in rows:
        put_var(out,x-a);put_var(out,y-b);a,b=x,y
    return bytes(out)

def encode_page(raw):
    require(0<len(raw)<=PAGE_ROWS*ENTRY.size and len(raw)%ENTRY.size==0,"locator page extent")
    rows=list(ENTRY.iter_unpack(raw));n=len(rows)
    delta=delta_body(rows)
    options=[b"\0"+raw,b"\1"+zlib.compress(raw,9),b"\2"+delta,b"\3"+zlib.compress(delta,9)]
    a,b=rows[0];da,db=(rows[1][0]-a,rows[1][1]-b) if n>1 else (0,0)
    if all(x==a+i*da and y==b+i*db for i,(x,y) in enumerate(rows)):
        options.append(b"\4"+AFFINE.pack(a,b,da,db))
    return min(options,key=lambda w:(len(w),w))

def expand(data,maximum):
    obj=zlib.decompressobj()
    try:raw=obj.decompress(data,maximum+1)
    except zlib.error as e:raise ValueError("invalid locator compression") from e
    require(len(raw)<=maximum and obj.eof and not obj.unused_data and not obj.unconsumed_tail,"invalid locator compression extent")
    return raw

def decode_page(wire,count):
    require(type(count) is int and 1<=count<=PAGE_ROWS and 1<len(wire)<=1+count*ENTRY.size,"invalid locator page")
    mode=wire[0];data=wire[1:]
    if mode in (0,1):
        raw=data if mode==0 else expand(data,count*ENTRY.size)
        require(len(raw)==count*ENTRY.size,"invalid raw locator extent")
        rows=list(ENTRY.iter_unpack(raw))
    elif mode in (2,3):
        data=data if mode==2 else expand(data,count*20)
        pos=0
        def var():
            nonlocal pos
            value=0
            for j in range(10):
                require(pos<len(data),"short locator delta")
                v=data[pos];pos+=1
                require(j!=9 or v<=1,"locator delta overflow")
                value|=(v&127)<<(7*j)
                if v<128:
                    require(j==0 or v!=0,"noncanonical locator delta")
                    return value
            raise ValueError("unterminated locator delta")
        a=b=0;rows=[]
        for _ in range(count):
            a+=var();b+=var();require(a<=LIMIT and b<=LIMIT,"locator overflow")
            rows.append((a,b))
        require(pos==len(data),"trailing locator deltas")
    elif mode==4:
        require(len(data)==AFFINE.size,"invalid affine locator")
        a,b,da,db=AFFINE.unpack(data)
        require(a+(count-1)*da<=LIMIT and b+(count-1)*db<=LIMIT,"affine locator overflow")
        require(count!=1 or (da==0 and db==0),"noncanonical singleton affine page")
        rows=[(a+i*da,b+i*db) for i in range(count)]
    else:raise ValueError("unknown locator page mode")
    require(all(x>=a and y>=b for (a,b),(x,y) in zip(rows,rows[1:])),"unordered locators")
    return rows

def write_pages(out,entries):
    """Stream pages and spool only their fixed-width physical offsets."""
    count=0;h=hashlib.sha256();page=bytearray();modes={}
    with tempfile.TemporaryFile() as directory:
        def flush():
            if not page:return
            wire=encode_page(bytes(page))
            require(decode_page(wire,len(page)//ENTRY.size)==list(ENTRY.iter_unpack(page)),"locator page inverse mismatch")
            directory.write(U64.pack(out.tell()))
            out.write(wire);h.update(wire)
            modes[wire[0]]=modes.get(wire[0],0)+1;page.clear()
        for item in entries:
            require(len(item)==ENTRY.size,"invalid locator entry")
            page.extend(item);count+=1
            if len(page)==PAGE_ROWS*ENTRY.size:flush()
        flush();directory.write(U64.pack(out.tell()))
        directory.seek(0)
        while True:
            chunk=directory.read(old.CHUNK)
            if not chunk:break
            out.write(chunk);h.update(chunk)
    out.write(h.digest())
    return count,modes

def build(archive,destination,stride=1024,max_notes=ghx.DEFAULT_LIMIT):
    require(type(stride) is int and stride in old.STRIDES,"invalid ordinal stride")
    ghx.distinct(archive,destination)
    with paged.PagedReader(archive) as reader:
        before,digest,records=old.validated_source(archive,reader,max_notes)
        with ghx.atomic_output(destination) as out:
            out.write(HEADER.pack(MAGIC,stride,reader.total,reader.block_count,before[2],digest,records))
            count,modes=write_pages(out,old.points(reader,stride))
            require(count==(reader.total+stride-1)//stride,"locator count mismatch")
            size=out.tell()
            require(before==old.signature(os.fstat(reader.file.fileno()))==old.signature(os.stat(archive)),"archive changed during build")
        return dict(notes=reader.total,blocks=reader.block_count,stride=stride,
                    index_entries=count,index_bytes=size,old_index_bytes=HEADER.size+count*ENTRY.size+old.DIGEST,
                    page_modes=modes,archive_sha256=digest.hex(),record_sha256=records.hex())

class View(old.View):
    """One bounded page decode per uncached locator; existing target-block reader."""
    def __init__(self,archive,index,max_notes=ghx.DEFAULT_LIMIT):
        self.reader=paged.PagedReader(archive);self.index=None
        try:
            self.index=open(index,"rb");self.index_signature=old.signature(os.fstat(self.index.fileno()))
            magic,self.stride,self.total,self.blocks,source_size,source_hash,self.record_hash=HEADER.unpack(ghx.exact_read(self.index,HEADER.size))
            require(magic==MAGIC and self.stride in old.STRIDES,"invalid compressed ordinal header")
            require(self.total==self.reader.total and self.blocks==self.reader.block_count,"ordinal source counters")
            self.entries=(self.total+self.stride-1)//self.stride
            self.pages=(self.entries+PAGE_ROWS-1)//PAGE_ROWS
            self.directory=self.index_signature[2]-old.DIGEST-(self.pages+1)*U64.size
            require(self.directory>=HEADER.size,"invalid locator directory extent")
            self.source_signature,digest,records=old.validated_source(archive,self.reader,max_notes)
            require(source_size==self.source_signature[2] and source_hash==digest and self.record_hash==records,"ordinal source binding")
            # Verify the exact stored index bytes and every locator against
            # independently validated source block counts, without retaining pages.
            self.index.seek(HEADER.size);h=hashlib.sha256()
            left=self.index_signature[2]-HEADER.size-old.DIGEST
            while left:
                chunk=ghx.exact_read(self.index,min(left,old.CHUNK));h.update(chunk);left-=len(chunk)
            require(ghx.exact_read(self.index,old.DIGEST)==h.digest(),"compressed locator digest")
            require(self.offset(0)==HEADER.size and self.offset(self.pages)==self.directory,"locator directory boundaries")
            expected=iter(old.points(self.reader,self.stride))
            for page in range(self.pages):
                for pair in self.read_page(page):
                    require(next(expected,None)==ENTRY.pack(*pair),"compressed locator mismatch")
            require(next(expected,None) is None,"missing locator entries")
            self._stable();self.cached=None;self.page_cache=None
        except BaseException:
            self.close();raise
    def offset(self,i):
        require(0<=i<=self.pages,"locator page ordinal")
        self.index.seek(self.directory+i*U64.size)
        return U64.unpack(ghx.exact_read(self.index,U64.size))[0]
    def read_page(self,i):
        require(0<=i<self.pages,"locator page ordinal")
        start,end=self.offset(i),self.offset(i+1)
        count=min(PAGE_ROWS,self.entries-i*PAGE_ROWS)
        require(HEADER.size<=start<end<=self.directory and end-start<=1+count*ENTRY.size,"locator page bounds")
        self.index.seek(start)
        return decode_page(ghx.exact_read(self.index,end-start),count)
    def locator(self,bucket):
        page,local=divmod(bucket,PAGE_ROWS)
        if self.page_cache is None or self.page_cache[0]!=page:
            self.page_cache=(page,self.read_page(page))
        return self.page_cache[1][local]
    def _locate(self,i):
        bucket=i//self.stride;block,first=self.locator(bucket)
        require(block<self.blocks and first<=bucket*self.stride<=i,"invalid ordinal locator")
        for steps in range(1,self.stride+1):
            n=old.count_only(self.reader,block)
            if i<first+n:return block,first,n,steps
            first+=n;block+=1
            require(block<self.blocks,"ordinal locator overflow")
        raise ValueError("ordinal scan bound exceeded")
