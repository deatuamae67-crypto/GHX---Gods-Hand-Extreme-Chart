"""Independent research inverse; no import of the proposed encoder."""
import struct
import validate_ghx as v
import lzma

MAX=8*1024**2

class Input:
    def __init__(self,data):self.data=data;self.pos=0
    def read(self,n):
        if not 0<=n<=len(self.data)-self.pos:raise ValueError("short input")
        result=self.data[self.pos:self.pos+n];self.pos+=n;return result
    def integer(self):
        value=0
        for i in range(10):
            b=self.read(1)[0]
            if i==9 and b>1:raise ValueError("overflow")
            value+=(b%128)*128**i
            if b<128:
                if i and not b:raise ValueError("noncanonical integer")
                return value
        raise ValueError("unterminated integer")
    def done(self):return self.pos==len(self.data)

def decode(data,n):
    if not 0<n<=MAX or not 0<len(data)<=MAX:raise ValueError("bad extent")
    src=Input(data);precision=src.read(1)[0];k=src.integer()
    if precision not in (12,16,20,24) or not 2<=k<=256:raise ValueError("bad alphabet")
    total=2**precision;table=[];start=0;previous=-1
    for i in range(k):
        symbol=src.read(1)[0];frequency=src.integer() if i<k-1 else total-start
        if symbol<=previous or not 0<frequency<=total-start-(k-i-1):raise ValueError("bad table")
        table.append((start,start+frequency,symbol));start+=frequency;previous=symbol
    if start!=total:raise ValueError("bad sum")
    state=int.from_bytes(src.read(5),"little");low=2**31
    if not low<=state<256*low:raise ValueError("bad state")
    out=bytearray()
    for _ in range(n):
        quotient,slot=divmod(state,total)
        # Independent binary search over upper interval bounds.
        a,b=0,len(table)
        while a<b:
            m=(a+b)//2
            if table[m][1]<=slot:a=m+1
            else:b=m
        begin,end,symbol=table[a]
        out.append(symbol);state=(end-begin)*quotient+slot-begin
        while state<low:state=state*256+src.read(1)[0]
    if state!=low or not src.done():raise ValueError("bad terminal state")
    return bytes(out)

def columns(payload,expected):
    if not 0<expected<=MAX or not 0<len(payload)<=MAX:raise ValueError("bad extent")
    src=Input(payload);rows=src.integer();entries=[];total=24
    if not 0<rows<=expected//8:raise ValueError("bad rows")
    for _ in range(5):
        codec=src.read(1)[0];n=src.integer();stored=src.integer();total+=n
        if codec not in (0,1,7,21,31) or not rows<=n or not 0<stored<=n or total>MAX:raise ValueError("bad entry")
        entries.append((codec,n,stored))
    streams=[]
    for codec,n,stored in entries:
        data=src.read(stored)
        if codec==31:raw=decode(data,n)
        elif codec==21:raw=v.inverse_raw_lzma(data,n)
        else:raw=v.decode(codec,data,n)
        if len(raw)!=n:raise ValueError("bad column size")
        streams.append(raw)
    if not src.done():raise ValueError("trailing data")
    return v.inverse_columns(struct.pack("<6I",rows,*map(len,streams))+b"".join(streams),expected)
