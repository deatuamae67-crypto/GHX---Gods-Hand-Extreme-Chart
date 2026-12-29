"""Experimental first-order byte model, with previous high nibble as context."""
import struct
import ghx_rans

def encode(data):
    if not 0<len(data)<=ghx_rans.MAX:
        raise ValueError("invalid input size")
    groups=[bytearray() for _ in range(16)]
    context=0
    for b in data:
        groups[context].append(b)
        context=b>>4
    streams=[ghx_rans.encode(g) if g else b"" for g in groups]
    return b"".join(struct.pack("<II",len(g),len(s)) for g,s in zip(groups,streams))+b"".join(streams)

def decode(data,size):
    if not 0<size<=ghx_rans.MAX or len(data)<128:
        raise ValueError("invalid frame")
    entries=list(struct.iter_unpack("<II",data[:128]))
    if sum(n for n,_ in entries)!=size or sum(k for _,k in entries)!=len(data)-128:
        raise ValueError("invalid context dimensions")
    groups=[]
    pos=128
    for n,k in entries:
        if bool(n)!=bool(k):
            raise ValueError("invalid empty context")
        groups.append(ghx_rans.decode(data[pos:pos+k],n) if n else b"")
        pos+=k
    cursors=[0]*16
    result=bytearray()
    context=0
    for _ in range(size):
        i=cursors[context]
        if i>=len(groups[context]):
            raise ValueError("context exhausted")
        b=groups[context][i]
        cursors[context]+=1
        result.append(b)
        context=b>>4
    if any(i!=len(g) for i,g in zip(cursors,groups)):
        raise ValueError("unused context symbols")
    return bytes(result)
