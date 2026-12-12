import hashlib
import random
import unittest
import explicit_id_profile_research as e
import extended_explicit_id_research as x
import compact_explicit_directory_research as c
from test_explicit_id_profile import fixture


class CompactExplicitDirectory(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            x.zstd(); x.brotli()
        except RuntimeError as exc:
            raise unittest.SkipTest(str(exc))

    def test_roundtrip(self):
        for k, kind in ((1,'cycle'), (2,'uniform'), (3,'rare'), (256,'uniform'), (4096,'rare')):
            raw, ids, keys = fixture(5003,k,kind); digest = hashlib.sha256(raw).digest()
            for parent, meta in x.candidates(raw,(256,4096,65536)):
                wire = c.compact(parent,len(raw)); v=c.View(wire,len(raw)); old=x.View(parent,len(raw))
                self.assertLess(len(wire),len(parent)); self.assertEqual(v.data,old.data)
                self.assertEqual(v.verify(digest),digest); self.assertEqual(c.decode(wire,len(raw)),raw)
                for p in range(v.pages):
                    self.assertEqual(v.page(p),old.page(p))
                    self.assertEqual([e.id_at(v.page(p),i,v.width) for i in range(v.page_count(p))],ids[p*v.stride:p*v.stride+v.page_count(p)])
                for i in (0,255,256,4095,4096,len(ids)-1):
                    self.assertEqual(v.record_at(i),keys[ids[i]])
                self.assertEqual(v.offset(v.pages),len(v.data))
                if v.pages==1:self.assertEqual(len(v.directory),0)
                with self.assertRaises(ValueError):v.verify(bytes(32))
                with self.assertRaises(ValueError):v.record_at(0)
                with self.assertRaises(ValueError):x.View(wire,len(raw))
    def test_offsets(self):
        for size in (2,255,256,257,65536,65537,1<<23):
            rng=random.Random(size); points=sorted(rng.sample(range(1,size),min(20,size-1)))
            data=c.pack_offsets(points,size);width=max(1,(size-1).bit_length())
            self.assertEqual(len(data),(len(points)*width+7)//8)
            v=object.__new__(c.View);v.pages=len(points)+1;v.offset_width=width;v.stored_size=size;v.directory=data
            self.assertEqual([v.offset(i) for i in range(v.pages+1)],[0]+points+[size])
            for i in (-1,v.pages+1):
                with self.assertRaises(ValueError):v.offset(i)
        for points in ((0,), (4,3), (3,3), (10,)):
            with self.assertRaises(ValueError):c.pack_offsets(points,10)
    def test_corruption(self):
        raw,_,_=fixture(513,3,'cycle'); parent,_=x.candidates(raw,(256,))[0]
        wire=c.compact(parent,len(raw));v=c.View(wire,len(raw));start=e.HEAD.size+e.HEAD.unpack_from(wire)[7]
        end=start+len(v.directory)
        for bad in (wire[:-1],wire+b'x',wire[:start]+bytes(len(v.directory))+wire[end:],b'GHE3'+wire[4:]):
            with self.assertRaises(ValueError):c.decode(bad,len(raw))
        if ((v.pages-1)*v.offset_width)%8:
            with self.assertRaises(ValueError):c.decode(wire[:end-1]+bytes([wire[end-1]|128])+wire[end:],len(raw))


if __name__=='__main__':unittest.main()
