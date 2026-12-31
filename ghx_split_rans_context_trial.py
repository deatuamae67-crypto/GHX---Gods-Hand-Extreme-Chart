"""Experimental positional contexts for packed uint64 residuals."""
import struct
import ghx_rans

def encode(data):
    if not 0<len(data)<=ghx_rans.MAX or len(data)%8:
        raise ValueError("invalid residual size")
    streams=[ghx_rans.encode(data[i::8]) for i in range(8)]
    return struct.pack("<8I",*(len(s) for s in streams))+b"".join(streams)

def decode(data,size):
    if not 0<size<=ghx_rans.MAX or size%8 or len(data)<32:
        raise ValueError("invalid contextual frame")
    lengths=struct.unpack_from("<8I",data)
    if any(n<9 for n in lengths) or sum(lengths)!=len(data)-32:
        raise ValueError("invalid contextual lengths")
    result=bytearray(size)
    pos=32
    for i,n in enumerate(lengths):
        result[i::8]=ghx_rans.decode(data[pos:pos+n],size//8)
        pos+=n
    return bytes(result)
