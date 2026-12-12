import hashlib
import unittest
import explicit_id_profile_research as e
import layered_explicit_id_research as g
import extended_explicit_id_research as x
from test_explicit_id_profile import fixture


class ExtendedExplicitID(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            x.zstd(); x.brotli()
        except RuntimeError as exc:
            raise unittest.SkipTest(str(exc))

    def test_native_codecs(self):
        for mode in (5,6):
            raw=bytes(65536);wire=x.encode_single(mode,raw)
            self.assertEqual(x.unpack(mode,wire,len(raw)),raw)
            for bad in (wire[:-1],wire+b'x',wire+wire):
                with self.assertRaises(ValueError):x.unpack(mode,bad,len(raw))
            for size in (len(raw)-1,len(raw)+1):
                with self.assertRaises(ValueError):x.unpack(mode,wire,size)
            for inner,outer in ((mode,1),(1,mode),(mode,4),(4,mode)):
                middle=x.encode_single(inner,raw)
                data=e.U32.pack(len(middle))+x.encode_single(outer,middle)
                if len(data)<len(middle):
                    self.assertEqual(x.unpack(inner|(outer<<4),data,len(raw)),raw)
                    with self.assertRaises(ValueError):x.unpack(inner|(outer<<4),data+b'x',len(raw))

    def test_profile(self):
        for k,kind in ((1,'cycle'),(2,'cycle'),(3,'rare'),(256,'uniform'),(1024,'rare')):
            raw,ids,keys=fixture(5003,k,kind);digest=hashlib.sha256(raw).digest()
            prior={m['stride']:len(w) for w,m in g.candidates(raw,(256,4096,65536))}
            for wire,info in x.candidates(raw,(256,4096,65536)):
                self.assertLessEqual(len(wire),prior[info['stride']])
                v=x.View(wire,len(raw));self.assertEqual(v.verify(digest),digest)
                self.assertEqual(x.decode(wire,len(raw)),raw)
                for p in range(v.pages):
                    self.assertEqual([e.id_at(v.page(p),i,v.width) for i in range(v.page_count(p))],ids[p*v.stride:p*v.stride+v.page_count(p)])
                for i in (0,255,256,len(ids)-1):self.assertEqual(v.record_at(i),keys[ids[i]])
                for bad in (wire[:-1],wire+b'x',b'GHE2'+wire[4:]):
                    with self.assertRaises(ValueError):x.decode(bad,len(raw))
                with self.assertRaises(ValueError):v.verify(bytes(32))
                with self.assertRaises(ValueError):v.record_at(0)


if __name__=='__main__':unittest.main()
