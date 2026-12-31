"""Experimental Elias-Fano directory with materialized select positions."""
import struct
from ghx_split_select_trial import SampledSelect
from ghx_split_offset_trial import pack_offsets,MAX_BLOCKS

def encode_offsets(lengths):
    raw=pack_offsets(lengths)
    n=struct.unpack_from("<I",raw)[0]+1
    values=struct.unpack_from("<"+"Q"*n,raw,4)
    total=values[-1]
    low=max(0,(total//n).bit_length()-1)
    lows=bytearray((n*low+7)//8)
    highs=bytearray(((total>>low)+n+7)//8)
    mask=(1<<low)-1
    for i,v in enumerate(values):
        if low:
            k=i*low
            start=k//8
            shift=k%8
            packed=((v&mask)<<shift).to_bytes((shift+low+7)//8,"little")
            for j,b in enumerate(packed):
                lows[start+j]|=b
        k=(v>>low)+i
        highs[k//8]|=1<<(k%8)
    return struct.pack("<IBQ",n,low,total)+lows+highs

class EliasOffsets:
    def __init__(self,data,total):
        if len(data)<13:
            raise ValueError("truncated Elias-Fano header")
        n,self.low,u=struct.unpack_from("<IBQ",data)
        if not 1<=n<=MAX_BLOCKS+1 or u!=total or self.low!=max(0,(u//n).bit_length()-1):
            raise ValueError("invalid Elias-Fano dimensions")
        size=(n*self.low+7)//8
        bits=(u>>self.low)+n
        if len(data)!=13+size+(bits+7)//8:
            raise ValueError("invalid Elias-Fano length")
        self.count=n-1
        self.lows=bytes(data[13:13+size])
        high=data[13+size:]
        self.select=SampledSelect(high,bits)
        if self.select.count!=n or self.offset(0)!=0 or self.offset(n-1)!=u:
            raise ValueError("invalid Elias-Fano endpoints")
        if any(self.offset(i)>=self.offset(i+1) for i in range(n-1)):
            raise ValueError("non-increasing offsets")

    def offset(self,i):
        if not 0<=i<=self.count:
            raise IndexError("offset outside index")
        k=i*self.low
        start=k//8
        value=int.from_bytes(self.lows[start:start+(k%8+self.low+7)//8],"little")
        return ((self.select[i]-i)<<self.low)|((value>>(k%8))&((1<<self.low)-1))

    def span(self,i):
        if not 0<=i<self.count:
            raise IndexError("block outside index")
        a=self.offset(i)
        return a,self.offset(i+1)-a
