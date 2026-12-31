"""Experimental packed offsets; fixed byte width selected from payload size."""
from ghx_split_offset_trial import pack_offsets,OffsetDirectory,MAX_BLOCKS
import struct

def encode_offsets(lengths):
    raw=pack_offsets(lengths)
    count=struct.unpack_from("<I",raw)[0]
    total=struct.unpack_from("<Q",raw,4+8*count)[0]
    width=max(1,(total.bit_length()+7)//8)
    return struct.pack("<IB",count,width)+b"".join(
        struct.unpack_from("<Q",raw,4+8*i)[0].to_bytes(width,"little")
        for i in range(count+1))

class CompactOffsets:
    def __init__(self,data,total):
        if len(data)<6:
            raise ValueError("truncated compact index")
        self.count,self.width=struct.unpack_from("<IB",data)
        if self.count>MAX_BLOCKS or not 1<=self.width<=8 or len(data)!=5+self.width*(self.count+1):
            raise ValueError("invalid compact index")
        self.data=bytes(data)
        previous=self.offset(0)
        if previous!=0:
            raise ValueError("invalid first offset")
        for i in range(1,self.count+1):
            current=self.offset(i)
            if current<=previous:
                raise ValueError("non-increasing offset")
            previous=current
        if previous!=total:
            raise ValueError("payload mismatch")

    def offset(self,i):
        if not 0<=i<=self.count:
            raise IndexError("offset outside index")
        start=5+i*self.width
        return int.from_bytes(self.data[start:start+self.width],"little")

    def span(self,i):
        if not 0<=i<self.count:
            raise IndexError("block outside index")
        start=self.offset(i)
        return start,self.offset(i+1)-start
