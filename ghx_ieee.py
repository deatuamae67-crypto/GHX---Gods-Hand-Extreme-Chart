"""Exact IEEE binary64 lexical columns for GHX codec 17."""
from decimal import Decimal
import math
import re
import struct
import ghx_columns as c
from ghx_binary import bits, unbits, patched_chunk, unpatch

MASK=(1<<64)-1
CHUNK=128
NUMBER=re.compile(rb"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?\Z")


def render(word,style):
    value=struct.unpack("<d",struct.pack("<Q",word))[0]
    if not math.isfinite(value):raise ValueError("nonfinite binary64")
    exact=Decimal.from_float(value)
    return (str(exact) if style==0 else format(exact,"f")).encode("ascii")


def words(tokens):
    values=[];styles={0,1}
    for t in tokens:
        if len(t)>1100 or not NUMBER.fullmatch(t):return None
        try:value=float(t)
        except (ValueError,OverflowError):return None
        if not math.isfinite(value):return None
        word=struct.unpack("<Q",struct.pack("<d",value))[0]
        styles={s for s in styles if render(word,s)==t}
        if not styles:return None
        values.append(word)
    return (min(styles),values) if values else None


def residuals(values,predictor):
    last=gap=0
    for v in values:
        if predictor==0:r=v
        elif predictor==1:r=v^last
        elif predictor==2:r=(v-last)&MASK
        else:r=(v-last-gap)&MASK
        yield r
        gap=(v-last)&MASK;last=v


def chunk_data(chunk,method):
    width=max(chunk).bit_length()
    if method==0:return bytes([width])+bits(chunk,width)
    if method==1:
        width=(width+7)//8
        return bytes([width])+b"".join(bytes((v>>(8*b))&255 for v in chunk) for b in range(width))
    out=bytearray()
    for v in chunk:c.put(out,v)
    return bytes(out)


def candidates(tokens,patched=False):
    parsed=words(tokens)
    if parsed is None:return
    style,values=parsed
    for predictor in range(4):
        res=list(residuals(values,predictor))
        streams=[bytearray((style,predictor,method)) for method in range(4)]
        for i in range(0,len(res),CHUNK):
            chunk=res[i:i+CHUNK]
            options=[chunk_data(chunk,m) for m in range(3)]
            for m,encoded in enumerate(options):streams[m].extend(encoded)
            m=min(range(3),key=lambda j:(len(options[j]),j))
            streams[3].append(m);streams[3].extend(options[m])
        for stream in streams:
            if len(stream)<=c.LIMIT:yield bytes(stream)
        if patched:
            stream=bytes((style,predictor,4))+b"".join(patched_chunk(res[i:i+CHUNK]) for i in range(0,len(res),CHUNK))
            if len(stream)<=c.LIMIT:yield stream


def expand(data,count,patched=False):
    cur=c.Cursor(data)
    style,predictor,method=cur.take(3)
    if style>1 or predictor>3 or method>(4 if patched else 3):raise ValueError("invalid IEEE header")
    out=bytearray();last=gap=0
    for base in range(0,count,CHUNK):
        n=min(CHUNK,count-base)
        m=cur.take(1)[0] if method==3 else method
        if m==0:res=unbits(cur,n,cur.take(1)[0])
        elif m==1:
            w=cur.take(1)[0]
            if w>8:raise ValueError("invalid IEEE plane width")
            plane=cur.take(w*n)
            res=(int.from_bytes(plane[j::n],"little") for j in range(n))
        elif m==2:res=(cur.var() for _ in range(n))
        elif m==4 and method==4:res=unpatch(cur,n,cur.take(1)[0])
        else:raise ValueError("invalid adaptive IEEE method")
        for r in res:
            if predictor==0:v=r
            elif predictor==1:v=r^last
            elif predictor==2:v=(last+r)&MASK
            else:v=(last+gap+r)&MASK
            gap=(v-last)&MASK;last=v
            token=render(v,style)
            out.append(13);c.put_blob(out,token)
            if len(out)>c.LIMIT:raise ValueError("expanded IEEE column exceeds limit")
    if not cur.done():raise ValueError("trailing IEEE column")
    return bytes(out)
