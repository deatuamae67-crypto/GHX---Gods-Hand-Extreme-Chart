"""GHXL0001 writer. Pass actual records, no logical note counts."""
import struct,json,math
import zstandard as z

class Writer:
    def __init__(self,f,manifest):
        self.f=f
        self.last=0
        self.sections=len(manifest['song']['notes'])
        self.types=len(manifest['types'])
        raw=json.dumps(manifest,allow_nan=False,separators=(',',':')).encode()
        if len(raw)>1048576 or self.sections>65536 or self.types>255:raise ValueError('manifest')
        f.write(b'GHXL0001'+struct.pack('<I',len(raw))+raw)
    def _block(self,s,t,w,raw):
        if not self.last<=s<self.sections or not 0<=t<1e12 or not 0<len(raw)<=65536:raise ValueError('block')
        self.last=s
        x=z.ZstdCompressor(level=3).compress(raw)
        self.f.write(struct.pack('<HBHId',s,w,1,len(x),t)+x)
    def taps(self,s,anchor,entries):
        data=bytearray()
        for delta,lane in entries:
            if not 0<=delta<32 or not 0<=lane<8:raise ValueError('tap')
            data.append(delta<<3|lane)
            if len(data)>65536:raise ValueError('split the block')
        self._block(s,anchor,1,data)
    def extended(self,s,entries):
        data=bytearray()
        for t,l,h,y,a in entries:
            if not(0<=t<1e12 and 0<=l<8 and 0<=h<1e12 and 0<=y<=self.types and a in (0,1)):raise ValueError('note')
            data.extend(struct.pack('<dBfBBB',t,l,h,y,a,0))
            if len(data)>65536:raise ValueError('split the block')
        self._block(s,0,16,data)
