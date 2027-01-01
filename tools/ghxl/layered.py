"""GHXL0001 bounded reference reader. Python 3.10+ and zstandard."""
import json, math, struct, sys, hashlib
from bisect import bisect_right
from pathlib import Path
import zstandard as z

def require(test):
    if not test:
        raise ValueError("Invalid layered chart")

def unpack(x):
    require(0 < z.frame_content_size(x) <= 1048576 and z.get_frame_parameters(x).window_size <= 1048576)
    return z.ZstdDecompressor().decompress(x, allow_extra_data=False)

def read(path):
    if path.suffix.lower()=='.zip':
        from zipfile import ZipFile
        with ZipFile(path) as pack:
            entries=[e for e in pack.infolist() if e.filename.lower().endswith('-layered.ghx')]
            require(len(entries)==1 and entries[0].file_size<=32<<20)
            with pack.open(entries[0]) as stream:
                yield from parse(stream)
        return
    yield from loose(path)

def loose(path):
    require(path.stat().st_size <= 32<<20)
    with path.open('rb') as f:
        yield from parse(f)

def parse(f):
        require(f.read(8)==b'GHXL0001')
        n,=struct.unpack('<I',f.read(4))
        require(0<n<=1048576)
        meta=json.loads(f.read(n))
        prev=work=cached=0
        cache={}
        while head:=f.read(17):
            s,w,d,n,t=struct.unpack('<HBHId',head)
            work+=d
            require(prev<=s<len(meta['song']['notes']) and 1<=d<=512 and 0<n<=1048576 and work<=600000 and 0<=t<1e12)
            prev=s
            x=f.read(n)
            require(len(x)==n and (w==1 or (w==16 and d==1)))
            key=(d,x)
            if d>1 and key in cache:
                lane,count=cache[key]
                yield s,t,lane,0,0,0,count
                continue
            copies=1
            for _ in range(d-1):
                y=unpack(x)
                require(0<z.frame_content_size(y)<=1048576 and z.get_frame_parameters(y).window_size<=1048576)
                obj=z.ZstdDecompressor().decompressobj()
                obj.decompress(y)
                require(obj.eof)
                x=y[:len(y)-len(obj.unused_data)]
                q,r=divmod(len(y),len(x))
                require(not r and 1<=q<=32 and x*q==y)
                copies*=q
            raw=unpack(x)
            if w==1 and raw[0]<8 and raw==raw[:1]*len(raw):
                if d>1 and cached+n<=8<<20 and len(cache)<4096:
                    cache[key]=(raw[0],copies*len(raw))
                    cached+=n
                yield s,t,raw[0],0,0,0,copies*len(raw)
            elif w==1:
                require(d==1)
                for byte in raw:
                    t+=(byte>>3)/1024
                    yield s,t,byte&7,0,0,0,1
            else:
                for t,l,h,y,a,r in struct.iter_unpack('<dBfBBB',raw):
                    require(0<=t<1e12 and l<256 and 0<=h<1e12 and y<=len(meta['types']) and a<=1 and not r)
                    yield s,t,l,h,y,a,1

class Index:
    def __init__(self,path):
        self.rows=[]; self.ends=[]; self.total=0
        for *note,count in read(path):
            self.total+=count
            self.rows.append(note)
            self.ends.append(self.total)
    def at(self,i):
        if not 0<=i<self.total: raise IndexError(i)
        return i,self.rows[bisect_right(self.ends,i)]
    def peak(self):
        points=sorted((row[1],end-start) for row,start,end in zip(self.rows,[0]+self.ends,self.ends))
        j=cur=best=0
        for t,n in points:
            cur+=n
            while t-points[j][0]>=1000:
                cur-=points[j][1];j+=1
            best=max(cur,best)
        return best

if __name__=='__main__':
    ix=Index(Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).with_name('abode-of-the-dead-layered.ghx'))
    print('Total',ix.total,'\nPeak NPS',ix.peak())
    for i in sorted({i for i in [0,17649,17650,ix.total-1] if 0<=i<ix.total}):print(ix.at(i))
    for end in ix.ends[:-1]:ix.at(end-1);ix.at(end)

