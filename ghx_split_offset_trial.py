"""Experimental offset directory, independent of production GHX framing."""
import struct
from itertools import islice

MAX_BLOCKS = 65536

def pack_offsets(lengths):
    lengths = list(islice(lengths, MAX_BLOCKS+1))
    if len(lengths)>MAX_BLOCKS:
        raise ValueError("directory budget exceeded")
    offsets=[0]
    for length in lengths:
        if not isinstance(length,int) or length<=0 or offsets[-1]+length>=1<<64:
            raise ValueError("invalid block length")
        offsets.append(offsets[-1]+length)
    return struct.pack("<I",len(lengths))+struct.pack("<"+"Q"*len(offsets),*offsets)

class OffsetDirectory:
    def __init__(self,data,payload_bytes):
        if len(data)<12:
            raise ValueError("truncated directory")
        self.count=struct.unpack_from("<I",data)[0]
        if self.count>MAX_BLOCKS or len(data)!=4+8*(self.count+1):
            raise ValueError("invalid directory size")
        self.data=bytes(data)
        previous=self._offset(0)
        if previous!=0:
            raise ValueError("invalid initial offset")
        for i in range(1,self.count+1):
            current=self._offset(i)
            if current<=previous:
                raise ValueError("non-increasing offsets")
            previous=current
        if previous!=payload_bytes:
            raise ValueError("payload size mismatch")

    def _offset(self,i):
        return struct.unpack_from("<Q",self.data,4+8*i)[0]

    def span(self,i):
        if not isinstance(i,int) or not 0<=i<self.count:
            raise IndexError("block outside directory")
        start=self._offset(i)
        return start,self._offset(i+1)-start
