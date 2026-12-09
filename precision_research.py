"""Research-only high precision byte rANS and complete GHX cost accounting."""
from bisect import bisect_right
from collections import Counter
import hashlib
from pathlib import Path
import tempfile
import zlib
import ghx
import ghx_columns as c
import ghx_lzma
import ghx_paged as paged
import validate_paged
from regional_models import CountingSink
import train_models

PRECISIONS=(12,16,20,24)
LOW=1<<31
TAG=31  # hypothetical; never written to an actual GHX file

def model(data,precision):
    if precision not in PRECISIONS or not 0<len(data)<=c.LIMIT:raise ValueError("invalid model input")
    counts=Counter(data)
    # Keep a nonzero alternative even for a constant byte stream.
    # No special constant-stream or repeat instruction exists.
    if len(counts)==1:counts[(next(iter(counts))+1)&255]=0
    scale=1<<precision;free=scale-len(counts)
    f={b:1+n*free//len(data) for b,n in counts.items()}
    for b in sorted(counts,key=lambda b:(-(counts[b]*free%len(data)),b))[:scale-sum(f.values())]:f[b]+=1
    return f

def encode(data,precision):
    f=model(data,precision);header=bytearray((precision,));c.put(header,len(f))
    start=0;starts={}
    for i,b in enumerate(sorted(f)):
        header.append(b);starts[b]=start;start+=f[b]
        if i+1<len(f):c.put(header,f[b])
    state=LOW;body=bytearray();threshold=(LOW>>precision)<<8
    for b in reversed(data):
        freq=f[b]
        while state>=threshold*freq:
            body.append(state&255);state>>=8
        q,r=divmod(state,freq);state=(q<<precision)+r+starts[b]
    return bytes(header)+state.to_bytes(5,"little")+bytes(reversed(body))

def decode(data,size):
    if not 0<size<=c.LIMIT or not 0<len(data)<=c.LIMIT:raise ValueError("invalid high precision extent")
    cur=c.Cursor(data);p=cur.take(1)[0];n=cur.var()
    if p not in PRECISIONS or not 2<=n<=256:raise ValueError("invalid alphabet")
    scale=1<<p;starts=[];symbols=[];freq=[];total=0
    for i in range(n):
        b=cur.take(1)[0];f=cur.var() if i+1<n else scale-total
        if symbols and b<=symbols[-1] or not 0<f<=scale-total-(n-i-1):raise ValueError("invalid frequency")
        symbols.append(b);freq.append(f);starts.append(total);total+=f
    if total!=scale:raise ValueError("invalid frequency sum")
    state=int.from_bytes(cur.take(5),"little")
    if not LOW<=state<LOW*256:raise ValueError("invalid state")
    out=bytearray()
    for _ in range(size):
        slot=state&(scale-1);i=bisect_right(starts,slot)-1
        out.append(symbols[i]);state=freq[i]*(state>>p)+slot-starts[i]
        while state<LOW:state=(state<<8)|cur.take(1)[0]
    if state!=LOW or not cur.done():raise ValueError("invalid terminal state")
    return bytes(out)

def choose(data,precisions=PRECISIONS):
    """Charge descriptor overhead; only accept exact inverse."""
    options=[(0,data),(1,zlib.compress(data,9)),(21,ghx_lzma.encode(data,6))]
    if ghx.zstd is not None:
        payload=ghx.zstd.ZstdCompressor(level=19,write_checksum=True).compress(data)
        if ghx.zstd.get_frame_parameters(payload).window_size<=c.LIMIT:options.append((7,payload))
    for p in precisions:options.append((TAG,encode(data,p)))
    def key(item):
        codec,payload=item;desc=bytearray((codec,));c.put(desc,len(data));c.put(desc,len(payload))
        return len(desc)+len(payload),codec,payload[:1]
    codec,payload=min(options,key=key)
    return codec,payload

def columns(raw,precisions=PRECISIONS):
    transformed=c.transform(raw)
    if len(transformed)>c.LIMIT:raise ValueError("transformed extent")
    count,*sizes=c.HEAD.unpack_from(transformed);pos=c.HEAD.size
    head=bytearray();body=bytearray();c.put(head,count);stats=Counter()
    for n in sizes:
        data=transformed[pos:pos+n];pos+=n
        codec,payload=choose(data,precisions)
        head.append(codec);c.put(head,n);c.put(head,len(payload));body.extend(payload)
        if codec==TAG:stats[f"precision_{payload[0]}"]+=1
        else:stats[f"codec_{codec}"]+=1
    result=bytes(head+body)
    if len(result)>c.LIMIT:raise ValueError("payload extent")
    return result,stats

def decode_columns(payload,expected):
    if not 0<len(payload)<=c.LIMIT or not 0<expected<=c.LIMIT:raise ValueError("invalid block extent")
    cur=c.Cursor(payload);count=cur.var();entries=[];total=24
    if not 0<count<=expected//8:raise ValueError("invalid row count")
    for _ in range(5):
        codec=cur.take(1)[0];n=cur.var();stored=cur.var();total+=n
        if codec not in (0,1,7,21,TAG) or not count<=n<=c.LIMIT or not 0<stored<=n or total>c.LIMIT:
            raise ValueError("invalid column extent")
        entries.append((codec,n,stored))
    streams=[]
    for codec,n,stored in entries:
        data=cur.take(stored)
        streams.append(decode(data,n) if codec==TAG else ghx_lzma.decode(data,n) if codec==21 else ghx.decompress(codec,data,n))
    if not cur.done():raise ValueError("trailing block data")
    return c.restore(c.HEAD.pack(count,*map(len,streams))+b"".join(streams),expected)

def evaluate(source,max_notes):
    import precision_inverse
    source=Path(source);initial=train_models.fingerprint(source)
    report=validate_paged.validate(source,max_notes)
    stats=Counter();ordered=hashlib.sha256()
    with paged.PagedReader(source) as reader,tempfile.TemporaryFile() as pages,tempfile.TemporaryFile() as entries:
        if reader.revision!=8 or reader.base_revision!=4:raise ValueError("expected grouped base 4")
        sink=CountingSink();sink.write(ghx.HEADER.pack(b"GHX1",8))
        spool=paged.PageSpool(pages,entries,reader.page_rows,reader.indexed,True)
        for i in range(reader.block_count):
            codec,n,size,digest,payload=reader.block_payload(i)
            raw=reader.decode_payload(codec,payload,size)
            if ghx.digest(raw)!=digest:raise ValueError("block digest mismatch")
            ordered.update(raw);kind,data=codec,payload
            try:alternative,modes=columns(raw)
            except ValueError:alternative=None
            if alternative is not None:
                if decode_columns(alternative,size)!=raw or precision_inverse.columns(alternative,size)!=raw:
                    raise ValueError("inverse mismatch")
                stats.update(modes)
                if len(alternative)<len(payload):
                    kind,data=TAG,alternative;stats["replaced_blocks"]+=1
                    stats["payload_bytes_saved"]+=len(payload)-len(alternative)
            bounds=[str(v) for v in reader.temporal[i]] if reader.indexed else None
            spool.append(sink.tell(),bounds);paged.write_block(sink,kind,n,size,digest,data,True)
        spool.finish(sink,reader.root_chart,reader.total,group_width=reader.grouped.width)
        if ordered.hexdigest()!=report["record_sha256"]:raise ValueError("ordered digest mismatch")
        hypothetical=sink.tell()
    if train_models.fingerprint(source)!=initial:raise ValueError("source changed")
    return {"actual_notes":report["actual_notes"],"source_bytes":source.stat().st_size,
            "hypothetical_bytes":hypothetical,"selected_bytes":min(hypothetical,source.stat().st_size),
            "record_sha256":report["record_sha256"],"stats":dict(stats),"published_archive":False}
