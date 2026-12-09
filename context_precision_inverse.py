"""Independent contextual inverse, separate model parsing and state machine."""
import struct
import validate_ghx as v
from precision_inverse import Input,decode as order0

MAX=8*1024**2

def decode(data,n):
    if not 0<n<=MAX or not 0<len(data)<=MAX:raise ValueError("bad extent")
    src=Input(data);order,precision,k=src.read(3)
    if order not in (1,2,3) or precision not in (12,16,20,24) or not 1<=k<=16:raise ValueError("bad header")
    scale=2**precision
    def table():
        count=src.integer();start=0;previous=-1;rows=[]
        if not 2<=count<=256:raise ValueError("bad alphabet")
        for i in range(count):
            symbol=src.read(1)[0];frequency=src.integer() if i<count-1 else scale-start
            if symbol<=previous or not 0<frequency<=scale-start-(count-i-1):raise ValueError("bad frequency")
            rows.append((start,start+frequency,symbol));start+=frequency;previous=symbol
        if start!=scale:raise ValueError("bad sum")
        return rows
    fallback=table();tables={};previous=-1
    for _ in range(k):
        context=src.read(1)[0]
        if not previous<context<16:raise ValueError("bad context")
        tables[context]=table();previous=context
    low=2**31;state=int.from_bytes(src.read(5),"little")
    if not low<=state<256*low:raise ValueError("bad state")
    out=bytearray();a=b=c=0
    for _ in range(n):
        context=c%16 if order==1 else (13*b+7*c)%16 if order==2 else (11*a+13*b+7*c)%16
        # The encoder hash operates on shifted history; modulo 16 removes higher bytes.
        rows=tables.get(context,fallback);q,slot=divmod(state,scale)
        left,right=0,len(rows)
        while left<right:
            m=(left+right)//2
            if rows[m][1]<=slot:left=m+1
            else:right=m
        begin,end,symbol=rows[left]
        out.append(symbol);a,b,c=b,c,symbol
        state=(end-begin)*q+slot-begin
        while state<low:state=state*256+src.read(1)[0]
    if state!=low or not src.done():raise ValueError("bad terminal state")
    return bytes(out)

def columns(payload,expected):
    if not 0<expected<=MAX or not 0<len(payload)<=MAX:raise ValueError("bad extent")
    src=Input(payload);rows=src.integer();entries=[];total=24
    if not 0<rows<=expected//8:raise ValueError("bad rows")
    for _ in range(5):
        codec=src.read(1)[0];n=src.integer();stored=src.integer();total+=n
        if codec not in (0,1,7,21,31,32) or not rows<=n or not 0<stored<=n or total>MAX:raise ValueError("bad entry")
        entries.append((codec,n,stored))
    streams=[]
    for codec,n,stored in entries:
        data=src.read(stored)
        if codec==32:raw=decode(data,n)
        elif codec==31:raw=order0(data,n)
        elif codec==21:raw=v.inverse_raw_lzma(data,n)
        else:raw=v.decode(codec,data,n)
        if len(raw)!=n:raise ValueError("bad column size")
        streams.append(raw)
    if not src.done():raise ValueError("trailing data")
    return v.inverse_columns(struct.pack("<6I",rows,*map(len,streams))+b"".join(streams),expected)
