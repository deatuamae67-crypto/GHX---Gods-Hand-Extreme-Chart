"""Revision 5 archive-trained rANS; immutable five-column model bank."""
import struct
import zlib
import ghx_columns as c
import ghx_rans as r

def normalize(counts):
    total=sum(counts)
    if not total:return [16]*256
    f=[1+n*3840//total for n in counts]
    for b in sorted(range(256),key=lambda b:(-(counts[b]*3840%total),b))[:4096-sum(f)]:f[b]+=1
    return f

def check_models(models):
    if type(models) is not list or len(models)!=5:raise ValueError("invalid trained bank")
    for f in models:
        if type(f) is not list or len(f)!=256 or any(type(x) is not int or not 1<=x<=4096 for x in f) or sum(f)!=4096:
            raise ValueError("invalid trained frequencies")
    return models

def columns(raw):
    f=c.transform(raw)
    if len(f)>c.LIMIT:raise ValueError("transformed block exceeds limit")
    rows,*sizes=c.HEAD.unpack_from(f);pos=24;streams=[]
    for n in sizes:streams.append(f[pos:pos+n]);pos+=n
    return rows,streams

def encode_stream(data,f):
    starts=[];s=0
    for n in f:starts.append(s);s+=n
    state=r.LOW;stream=bytearray()
    for b in reversed(data):
        n=f[b]
        while state>=((r.LOW>>12)<<8)*n:
            stream.append(state&255);state>>=8
        state=(state//n<<12)+state%n+starts[b]
    return struct.pack("<I",state)+bytes(reversed(stream))

def decode_stream(data,size,f):
    # Reuse the strictly checked dynamic rANS decoder, with the bank
    # table reconstructed in memory rather than read from the payload.
    table=struct.pack("<H",256)+b"".join(struct.pack("<BH",b,n) for b,n in enumerate(f))
    return r.decode(table+data,size)

def encode_columns(rows,streams,models):
    """Choose by complete descriptor+payload size, not payload size alone."""
    head=bytearray();body=bytearray();c.put(head,rows)
    for data,f in zip(streams,models):
        candidates=[]
        for codec,payload in ((0,data),(1,zlib.compress(data,9)),(27,encode_stream(data,f))):
            if len(payload)>len(data):continue
            descriptor=bytearray((codec,));c.put(descriptor,len(data))
            if codec:c.put(descriptor,len(payload))
            candidates.append((len(descriptor)+len(payload),codec,descriptor,payload))
        _,_,descriptor,payload=min(candidates,key=lambda x:(x[0],x[1]))
        head+=descriptor;body+=payload
    return bytes(head+body)

def encode(raw,models):
    rows,streams=columns(raw)
    return encode_columns(rows,streams,models)

def decode(data,expected,models,unpack):
    if type(expected) is not int or not 0<expected<=c.LIMIT or not 0<len(data)<=c.LIMIT:raise ValueError("invalid trained block extent")
    check_models(models)
    cur=c.Cursor(data);rows=cur.var();entries=[];total=24
    if not 0<rows<=expected//8:raise ValueError("invalid trained row count")
    for _ in range(5):
        codec=cur.take(1)[0];n=cur.var();stored=cur.var() if codec else n
        total+=n
        if codec not in (0,1,27) or not rows<=n<=c.LIMIT or not 0<stored<=n or total>c.LIMIT:
            raise ValueError("invalid trained entry")
        entries.append((codec,n,stored))
    streams=[]
    for (codec,n,stored),f in zip(entries,models):
        payload=cur.take(stored)
        streams.append(decode_stream(payload,n,f) if codec==27 else unpack(codec,payload,n))
    if not cur.done():raise ValueError("trailing trained payload")
    return c.restore(c.HEAD.pack(rows,*map(len,streams))+b"".join(streams),expected)
