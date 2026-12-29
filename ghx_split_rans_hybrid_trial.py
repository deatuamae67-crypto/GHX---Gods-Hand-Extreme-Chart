"""Experimental sparse hybrid model: byte position and previous byte class."""
import struct
import ghx_rans

def encode(data):
    if not 0<len(data)<=ghx_rans.MAX:
        raise ValueError("invalid input size")
    groups={}
    prev=0
    for i,b in enumerate(data):
        c=((i&7)<<2)|(prev>>6)
        groups.setdefault(c,bytearray()).append(b)
        prev=b
    out=bytearray([len(groups)])
    streams=[]
    for c,g in sorted(groups.items()):
        s=ghx_rans.encode(g)
        out.extend(struct.pack("<BII",c,len(g),len(s)))
        streams.append(s)
    return bytes(out)+b"".join(streams)

def decode(data,size):
    if not 0<size<=ghx_rans.MAX or not data or not 1<=data[0]<=32:
        raise ValueError("invalid hybrid frame")
    end=1+9*data[0]
    if len(data)<end:
        raise ValueError("truncated directory")
    entries=list(struct.iter_unpack("<BII",data[1:end]))
    if sum(n for _,n,_ in entries)!=size or sum(k for _,_,k in entries)!=len(data)-end:
        raise ValueError("invalid dimensions")
    groups={}
    previous=-1
    pos=end
    for c,n,k in entries:
        if not previous<c<32 or not n or k<9:
            raise ValueError("invalid context")
        groups[c]=ghx_rans.decode(data[pos:pos+k],n)
        previous=c
        pos+=k
    cursors=[0]*32
    result=bytearray()
    prev=0
    for i in range(size):
        c=((i&7)<<2)|(prev>>6)
        g=groups.get(c,b"")
        j=cursors[c]
        if j>=len(g):
            raise ValueError("context exhausted")
        prev=g[j]
        result.append(prev)
        cursors[c]+=1
    if any(cursors[c]!=len(g) for c,g in groups.items()):
        raise ValueError("unused symbols")
    return bytes(result)
