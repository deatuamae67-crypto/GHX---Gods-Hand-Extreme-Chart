"""Experimental four-state byte rANS with shared static model."""
from collections import Counter
import struct
from ghx_rans import SCALE,LOW,MAX

def encode(data):
    if not 0<len(data)<=MAX:
        raise ValueError("invalid input size")
    counts=Counter(data)
    free=SCALE-len(counts)
    freq={b:1+c*free//len(data) for b,c in counts.items()}
    for b in sorted(counts,key=lambda b:(-(counts[b]*free%len(data)),b))[:SCALE-sum(freq.values())]:
        freq[b]+=1
    header=bytearray(struct.pack("<H",len(freq)))
    starts={}
    start=0
    for b in sorted(freq):
        starts[b]=start
        start+=freq[b]
        header.extend(struct.pack("<BH",b,freq[b]))
    states=[LOW]*4
    stream=bytearray()
    for i in range(len(data)-1,-1,-1):
        b=data[i]
        f=freq[b]
        s=states[i&3]
        while s>=((LOW>>12)<<8)*f:
            stream.append(s&255)
            s>>=8
        states[i&3]=((s//f)<<12)+s%f+starts[b]
    return bytes(header)+struct.pack("<4I",*states)+bytes(reversed(stream))

def decode(data,size):
    if not 0<size<=MAX or len(data)<21:
        raise ValueError("invalid sizes")
    count=struct.unpack_from("<H",data)[0]
    if not 1<=count<=256 or len(data)<18+3*count:
        raise ValueError("invalid alphabet")
    slots=[]
    pos=2
    previous=-1
    for _ in range(count):
        b,f=struct.unpack_from("<BH",data,pos)
        pos+=3
        if b<=previous or not 1<=f<=SCALE-len(slots):
            raise ValueError("invalid frequency")
        previous=b
        slots.extend([(b,f,len(slots))]*f)
    if len(slots)!=SCALE:
        raise ValueError("invalid frequency sum")
    states=list(struct.unpack_from("<4I",data,pos))
    pos+=16
    if any(not LOW<=s<LOW*256 for s in states):
        raise ValueError("invalid state")
    out=bytearray()
    for i in range(size):
        s=states[i&3]
        slot=s&(SCALE-1)
        b,f,start=slots[slot]
        out.append(b)
        s=f*(s>>12)+slot-start
        while s<LOW:
            if pos>=len(data):
                raise ValueError("truncated stream")
            s=(s<<8)|data[pos]
            pos+=1
        states[i&3]=s
    if pos!=len(data) or states!=[LOW]*4:
        raise ValueError("invalid terminal state")
    return bytes(out)
