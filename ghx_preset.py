"""Eight immutable rANS models shared by all blocks, with no external state."""
from collections import Counter
import math
import struct
from ghx_rans import LOW,SCALE,MAX

SEARCH_MAX=262144


def frequencies(model):
    if not 0<=model<8:raise ValueError("unknown preset model")
    f=[1]*256
    if model==6:
        f[0]+=3072
        for b in range(16):f[b]+=48
    else:
        symbols=(range(256),range(2),range(4),range(16),range(64),
                 tuple(range(16))+tuple(range(128,144)),(),range(32,128))[model]
        for b in symbols:f[b]+=3840//len(symbols)
    assert sum(f)==SCALE
    return f


MODELS=tuple(tuple(frequencies(i)) for i in range(8))
COSTS=tuple(tuple(12-math.log2(f) for f in model) for model in MODELS)
STARTS=tuple(tuple(sum(f[:b]) for b in range(256)) for f in MODELS)


def encode(data,model):
    if not 0<len(data)<=MAX or not 0<=model<8:raise ValueError("invalid preset input")
    freq=MODELS[model];start=STARTS[model]
    state=LOW;stream=bytearray()
    for b in reversed(data):
        f=freq[b]
        while state>=((LOW>>12)<<8)*f:
            stream.append(state&255);state>>=8
        state=(state//f<<12)+state%f+start[b]
    return bytes([model])+struct.pack("<I",state)+bytes(reversed(stream))


def best(data,upper):
    """Finite encoder shortlist; never change the decoder's wire bounds."""
    if not 0<len(data)<=SEARCH_MAX or upper<=5:return None
    counts=Counter(data)
    scores=[sum(n*cost[b] for b,n in counts.items()) for cost in COSTS]
    candidates=sorted(range(8),key=lambda i:(scores[i],i))[:2]
    packed=min((encode(data,i) for i in candidates),key=lambda p:(len(p),p[0]))
    return packed if len(packed)<upper else None


def decode(data,size):
    if not 0<size<=MAX or not 5<=len(data)<=MAX or data[0]>=8:
        raise ValueError("invalid preset framing")
    freq=MODELS[data[0]];starts=STARTS[data[0]]
    slots=[]
    for b,f in enumerate(freq):slots.extend([(b,f,starts[b])]*f)
    state=struct.unpack_from("<I",data,1)[0];pos=5
    if not LOW<=state<LOW*256:raise ValueError("invalid preset initial state")
    out=bytearray()
    for _ in range(size):
        slot=state&4095;b,f,start=slots[slot];out.append(b)
        state=f*(state>>12)+slot-start
        while state<LOW:
            if pos>=len(data):raise ValueError("truncated preset stream")
            state=(state<<8)|data[pos];pos+=1
    if pos!=len(data) or state!=LOW:raise ValueError("invalid preset termination")
    return bytes(out)
