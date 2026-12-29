"""Sampled select with bounded scanning and explicit sparse-group fallback."""
from array import array

class SampledSelect:
    STRIDE=32
    MAX_SPAN=256

    def __init__(self,data,bits):
        if not 0<=bits<=1<<20 or len(data)!=(bits+7)//8:
            raise ValueError("invalid bitvector")
        self.data=bytes(data)
        self.samples=array("I")
        self.sparse={}
        group=[]
        self.count=0
        for j,byte in enumerate(self.data):
            while byte:
                p=j*8+(byte&-byte).bit_length()-1
                if p>=bits:
                    raise ValueError("nonzero padding")
                group.append(p)
                self.count+=1
                if len(group)==self.STRIDE:
                    self._add(group)
                    group=[]
                byte &= byte-1
        if group:
            self._add(group)

    def _add(self,group):
        i=len(self.samples)
        self.samples.append(group[0])
        if group[-1]-group[0]>=self.MAX_SPAN:
            self.sparse[i]=array("I",group)

    def __getitem__(self,i):
        if not 0<=i<self.count:
            raise IndexError("select outside bitvector")
        group,local=divmod(i,self.STRIDE)
        if group in self.sparse:
            return self.sparse[group][local]
        start=self.samples[group]
        if local==0:
            return start
        first=start//8
        raw=int.from_bytes(self.data[first:first+33],"little")>>(start%8)
        for _ in range(local):
            raw &= raw-1
        return start+(raw&-raw).bit_length()-1
