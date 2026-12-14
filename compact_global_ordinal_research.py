"""GHO3 experimental seekable ordinal metadata; no note data or note emitters.

The reader must compare every locator against an independently supplied
source before lookup. Header hashes are bindings, not signatures. The
backing stream must remain immutable for the lifetime of the view.
"""
import hashlib
import struct
import tempfile
import zlib

MAGIC = b'GHO3'
STRIDES = (256, 1024, 4096)
ROWS = 256
LIMIT = (1 << 64) - 1
ENTRY = struct.Struct('<QQ')
U64 = struct.Struct('<Q')
AFFINE = struct.Struct('<QQQQ')
DIGEST = 32
CHUNK = 1 << 20


def require(ok, message):
    if not ok:
        raise ValueError(message)


def varint(n):
    require(type(n) is int and 0 <= n <= LIMIT, 'uint64 extent')
    out = bytearray()
    while n >= 128:
        out.append((n & 127) | 128)
        n >>= 7
    out.append(n)
    return bytes(out)


def read_var(read):
    n = 0
    for j in range(10):
        b = read(1)
        require(len(b) == 1, 'short locator integer')
        v = b[0]
        require(j < 9 or v <= 1, 'locator integer overflow')
        n |= (v & 127) << (7*j)
        if v < 128:
            require(not j or v, 'noncanonical locator integer')
            return n
    raise ValueError('locator integer overflow')


def expand(data, maximum):
    obj = zlib.decompressobj()
    try:
        raw = obj.decompress(data, maximum+1)
    except zlib.error as exc:
        raise ValueError('invalid locator compression') from exc
    require(len(raw) <= maximum and obj.eof and not obj.unused_data and not obj.unconsumed_tail, 'locator compression extent')
    return raw


# Only ordinary zlib streams; every existing decoder accepts these settings.
ZLIB_TUNING = tuple((level,15,8,zlib.Z_DEFAULT_STRATEGY) for level in (1,3,6)) + tuple(
    (9,15,8,strategy) for strategy in (zlib.Z_FILTERED,zlib.Z_HUFFMAN_ONLY,zlib.Z_RLE,zlib.Z_FIXED)) + tuple(
    (9,window,8,zlib.Z_DEFAULT_STRATEGY) for window in (9,10,11,12,13,14)) + tuple(
    (9,15,memory,zlib.Z_DEFAULT_STRATEGY) for memory in (1,3,5,7,9))


def tuned_zlib(data):
    best=zlib.compress(data,9)
    for level,window,memory,strategy in ZLIB_TUNING:
        obj=zlib.compressobj(level,zlib.DEFLATED,window,memory,strategy)
        wire=obj.compress(data)+obj.flush()
        if len(wire)<len(best):best=wire
    return best


def encode_page(raw, *, compact=True, tuned=False, alternate=None):
    require(0 < len(raw) <= ROWS*ENTRY.size and len(raw)%ENTRY.size == 0, 'locator page extent')
    rows = list(ENTRY.iter_unpack(raw)); n = len(rows)
    a = b = 0; delta = bytearray()
    for x,y in rows:
        delta += varint(x-a) + varint(y-b); a,b = x,y
    options = [b'\0'+raw, b'\1'+zlib.compress(raw,9), b'\2'+delta, b'\3'+zlib.compress(delta,9)]
    a,b = rows[0]; da,db = (rows[1][0]-a,rows[1][1]-b) if n>1 else (0,0)
    if all(x==a+i*da and y==b+i*db for i,(x,y) in enumerate(rows)):
        options.append(b'\4'+AFFINE.pack(a,b,da,db))
        if compact:
            options.append(b'\5'+b''.join(map(varint,(a,b,da,db))))
    best=bytes(min(options,key=lambda w:(len(w),w)))
    if tuned:
        for mode,body in ((1,raw),(3,delta)):
            candidate=bytes((mode,))+tuned_zlib(body)
            if len(candidate)<len(best):best=candidate
    if alternate is not None:
        for mode,body in ((1,raw),(3,bytes(delta))):
            for codec,_,wire in alternate(body):
                if codec==1 and len(wire)+1<len(best):best=bytes((mode,))+wire
    return best


def decode_page(wire, count, *, compact=True):
    import io
    require(type(count) is int and 1 <= count <= ROWS and 1 < len(wire) <= 1+count*ENTRY.size, 'locator page bounds')
    mode, data = wire[0],wire[1:]
    if mode in (0,1):
        raw = data if mode == 0 else expand(data,count*ENTRY.size)
        require(len(raw)==count*ENTRY.size,'raw locator extent')
        rows = list(ENTRY.iter_unpack(raw))
    elif mode in (2,3):
        stream = io.BytesIO(data if mode==2 else expand(data,count*20)); a=b=0;rows=[]
        for _ in range(count):
            a+=read_var(stream.read); b+=read_var(stream.read)
            require(a<=LIMIT and b<=LIMIT,'locator overflow');rows.append((a,b))
        require(not stream.read(1),'trailing locator deltas')
    elif mode==4 or (compact and mode==5):
        if mode==4:
            require(len(data)==AFFINE.size,'affine extent'); a,b,da,db=AFFINE.unpack(data)
        else:
            stream=io.BytesIO(data);a,b,da,db=(read_var(stream.read) for _ in range(4))
            require(not stream.read(1),'trailing affine bytes')
        require(a+(count-1)*da<=LIMIT and b+(count-1)*db<=LIMIT,'affine overflow')
        require(count!=1 or (da==0 and db==0),'singleton affine')
        rows=[(a+i*da,b+i*db) for i in range(count)]
    else:
        raise ValueError('unknown locator mode')
    require(all(x>=a and y>=b for (a,b),(x,y) in zip(rows,rows[1:])), 'unordered locators')
    return rows


def dimensions(stride,total,blocks,source_size):
    require(type(stride) is int and stride in STRIDES,'stride')
    require(all(type(v) is int and 0<=v<=LIMIT for v in (total,blocks,source_size)),'header extent')
    require(0<source_size and 0<=blocks<=total and bool(blocks)==bool(total),'source counters')
    entries=(total+stride-1)//stride
    return entries,(entries+ROWS-1)//ROWS


def dir_shape(pages, data_size):
    require(type(data_size) is int and 0<=data_size<=LIMIT,'page data extent')
    width=max(1,(data_size-1).bit_length()) if data_size else 1
    bits=max(0,pages-1)*width
    return width,(bits+7)//8


def write_index(out, entries, *, stride,total,blocks,source_size,source_hash,record_hash,compression_search="standard",max_bytes=LIMIT):
    """Write sequentially; spool page data and internal offsets, not all locators."""
    require(type(max_bytes) is int and 105<=max_bytes<=LIMIT,"index byte budget")
    require(compression_search in ("standard","tuned","libdeflate"),"index compression search")
    alternate=None
    if compression_search=="libdeflate":
        import alternate_deflate_research as backend
        lib=backend.library()
        alternate=lambda raw:backend.variants(raw,lib)
    expected,pages=dimensions(stride,total,blocks,source_size)
    require(isinstance(source_hash,bytes) and isinstance(record_hash,bytes) and len(source_hash)==len(record_hash)==DIGEST,'hash extent')
    count=0; page=bytearray(); modes={}; previous=(0,0)
    with tempfile.TemporaryFile() as data,tempfile.TemporaryFile() as offsets:
        def flush():
            if not page:return
            if data.tell():offsets.write(U64.pack(data.tell()))
            wire=encode_page(bytes(page),tuned=compression_search!="standard",alternate=alternate)
            require(decode_page(wire,len(page)//ENTRY.size)==list(ENTRY.iter_unpack(page)),'page inverse')
            require(data.tell()+len(wire)<=max_bytes,"index spool byte budget")
            data.write(wire);modes[wire[0]]=modes.get(wire[0],0)+1;page.clear()
        for item in entries:
            require(len(item)==ENTRY.size and count<expected,'locator count')
            a,b=ENTRY.unpack(item)
            require(previous[0]<=a<blocks and previous[1]<=b<=count*stride,'locator bounds')
            if count==0:require((a,b)==(0,0),'first locator')
            previous=(a,b);page.extend(item);count+=1
            if len(page)==ROWS*ENTRY.size:flush()
        flush();require(count==expected,'locator count')
        data_size=data.tell();width,directory_size=dir_shape(pages,data_size)
        head=MAGIC+bytes((STRIDES.index(stride),))+b''.join(map(varint,(total,blocks,source_size,data_size)))+source_hash+record_hash
        require(len(head)+data_size+directory_size+DIGEST<=max_bytes,"index byte budget")
        sha=hashlib.sha256();written=0
        def emit(raw):
            nonlocal written
            out.write(raw);sha.update(raw);written+=len(raw)
        emit(head);data.seek(0)
        while True:
            chunk=data.read(CHUNK)
            if not chunk:break
            emit(chunk)
        offsets.seek(0);acc=bits=0;buf=bytearray();found=0
        while True:
            raw=offsets.read(U64.size)
            if not raw:break
            require(len(raw)==U64.size,'offset spool extent')
            off=U64.unpack(raw)[0]; require(0<off<data_size,'offset extent')
            found+=1;acc|=off<<bits;bits+=width
            while bits>=8:buf.append(acc&255);acc>>=8;bits-=8
            if len(buf)>=65536:emit(buf);buf.clear()
        if bits:buf.append(acc)
        emit(buf)
        require(found==max(0,pages-1) and written==len(head)+data_size+directory_size,'index accounting')
        out.write(sha.digest())
    return dict(index_bytes=written+DIGEST,header_bytes=len(head),directory_bytes=directory_size,
                page_bytes=data_size,footer_bytes=DIGEST,entries=count,pages=pages,modes=modes)


class View:
    def __init__(self, stream, size):
        require(type(size) is int and 105<=size<=LIMIT,'index size')
        self.stream=stream;self.size=size;self.verified=False;self.cache=None
        stream.seek(0)
        require(stream.read(4)==MAGIC,'index magic')
        code=stream.read(1);require(len(code)==1 and code[0]<len(STRIDES),'stride code')
        self.stride=STRIDES[code[0]]
        self.total,self.blocks,self.source_size,self.data_size=(read_var(stream.read) for _ in range(4))
        self.source_hash=stream.read(DIGEST);self.record_hash=stream.read(DIGEST)
        require(len(self.source_hash)==len(self.record_hash)==DIGEST,'hash extent')
        self.header_size=stream.tell()
        self.entries,self.pages=dimensions(self.stride,self.total,self.blocks,self.source_size)
        self.width,self.directory_size=dir_shape(self.pages,self.data_size)
        self.directory=self.header_size+self.data_size
        require(self.directory+self.directory_size+DIGEST==size,'index extent')
        require(2*self.pages<=self.data_size<=self.pages+16*self.entries,'page data bounds')
        if self.pages==0:require(self.data_size==0,'empty page data')
        bits=max(0,self.pages-1)*self.width
        if bits%8:require(self.read_at(size-DIGEST-1,1)[0]>>(bits%8)==0,'directory padding')

    def read_at(self, offset, n):
        require(0<=offset<=self.size and 0<=n<=self.size-offset,'index read bounds')
        self.stream.seek(offset);data=self.stream.read(n)
        require(len(data)==n,'short index read')
        return data

    def offset(self, page):
        require(type(page) is int and 0<=page<=self.pages,'page ordinal')
        if page==0:return 0
        if page==self.pages:return self.data_size
        byte,shift=divmod((page-1)*self.width,8);n=(shift+self.width+7)//8
        return (int.from_bytes(self.read_at(self.directory+byte,n),'little')>>shift)&((1<<self.width)-1)

    def read_page(self,page):
        require(type(page) is int and 0<=page<self.pages,'page ordinal')
        a,b=self.offset(page),self.offset(page+1);n=min(ROWS,self.entries-page*ROWS)
        require(0<=a<b<=self.data_size and b-a<=1+n*ENTRY.size,'locator page extent')
        return decode_page(self.read_at(self.header_size+a,b-a),n)

    def verify(self,expected,*,source_hash,record_hash,total,blocks,source_size):
        self.verified=False;self.cache=None
        require((source_hash,record_hash,total,blocks,source_size)==(self.source_hash,self.record_hash,self.total,self.blocks,self.source_size),'source binding')
        sha=hashlib.sha256();pos=0
        while pos<self.size-DIGEST:
            chunk=self.read_at(pos,min(CHUNK,self.size-DIGEST-pos));sha.update(chunk);pos+=len(chunk)
        require(sha.digest()==self.read_at(pos,DIGEST),'index digest')
        items=iter(expected); count=0
        for page in range(self.pages):
            for pair in self.read_page(page):
                require(next(items,None)==ENTRY.pack(*pair),'locator/source mismatch');count+=1
        require(count==self.entries and next(items,None) is None,'locator/source count')
        self.verified=True

    def locator(self,bucket):
        require(self.verified,'unverified index')
        require(type(bucket) is int and 0<=bucket<self.entries,'locator ordinal')
        page,local=divmod(bucket,ROWS)
        if self.cache is None or self.cache[0]!=page:self.cache=(page,self.read_page(page))
        return self.cache[1][local]
