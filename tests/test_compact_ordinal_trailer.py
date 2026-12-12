import io
import os
import struct
import tempfile
import unittest
import compact_ordinal_trailer_research as t
import compact_global_ordinal_research as g

class VirtualTail:
    """Constant memory virtual seekable extent; only the final bytes exist."""
    def __init__(self,size,tail):
        self.size=size;self.tail=tail;self.pos=0;self.reads=[]
    def seek(self,pos):
        assert 0<=pos<=self.size;self.pos=pos
    def read(self,n):
        self.reads.append(n)
        n=min(n,self.size-self.pos);base=self.size-len(self.tail)
        result=b'\0'*max(0,min(n,base-self.pos))
        start=max(0,self.pos-base);result+=self.tail[start:start+n-len(result)]
        self.pos+=n;return result

class CompactTrailer(unittest.TestCase):
    def test_boundaries(self):
        sizes=[105,127,128,255,256,16383,16384,(1<<21)-1,1<<21,(1<<32)-1,1<<32,(1<<56)-1,1<<56,(1<<63)-1,1<<63,g.LIMIT-100]
        for index in sizes:
            wire=t.encode(index);size=60+index+len(wire)
            stream=VirtualTail(size,wire)
            self.assertEqual(t.read_extent(stream,size),t.Extent(60,index,len(wire)))
            self.assertEqual(stream.reads,[14]);self.assertLess(len(wire),24)
    def test_invalid(self):
        for index in (104,0,-1,True,g.LIMIT+1):
            with self.assertRaises(ValueError):t.encode(index)
        for tail in (b'\0GHX7',b'\0\xe9GHX7',b'\xff'*10+b'GHX7',b'\x02'+b'\x80'*9+b'GHX7',t.encode(105)[:-1],t.encode(105)+b'x',t.encode(105)[:-4]+b'GHXO',t.encode(999)):
            with self.assertRaises(ValueError):t.read_extent(VirtualTail(200,tail),200)
        for size in (0,-1,169,g.LIMIT+1,True):
            with self.assertRaises(ValueError):t.read_extent(io.BytesIO(),size)
    def test_exact_payload_and_index(self):
        import hashlib
        from compact_global_ordinal_benchmark import points
        from ordinal_slice import Slice
        for counts in ([],[100000],[4096]*129):
            prefix=b'P'*512;raw=io.BytesIO();items=list(points(counts,256))
            binding=dict(total=sum(counts),blocks=len(counts),source_size=len(prefix),source_hash=hashlib.sha256(prefix).digest(),record_hash=b'r'*32)
            g.write_index(raw,items,stride=256,**binding);index=raw.getvalue()
            old=prefix+index+struct.pack('<4sIQQ',b'GHXO',6,len(prefix),len(index))
            new=prefix+index+t.encode(len(index));extent=t.read_extent(io.BytesIO(new),len(new))
            self.assertEqual(old[:-24],new[:-extent.trailer]);self.assertEqual(extent.prefix,len(prefix))
            with tempfile.TemporaryDirectory() as tmp:
                path=os.path.join(tmp,'wire')
                with open(path,'wb') as f:f.write(new)
                s=Slice(path,extent.prefix,extent.index)
                try:
                    v=g.View(s,extent.index);v.verify(items,**binding)
                    for i,item in enumerate(items):self.assertEqual(v.locator(i),g.ENTRY.unpack(item))
                finally:s.close()
    @unittest.skipUnless(os.name=='posix','sparse test on POSIX')
    def test_sparse(self):
        prefix=(1<<32)+4093;index=160;wire=t.encode(index)
        with tempfile.TemporaryFile() as f:
            f.seek(prefix+index);f.write(wire);size=f.tell()
            self.assertEqual(t.read_extent(f,size),t.Extent(prefix,index,len(wire)))

if __name__=='__main__':unittest.main()
