import hashlib
import random
import unittest
import wide_entropy_research as w
import compact_wide_index_research as c
from test_wide_entropy import fixture


class CompactWideIndex(unittest.TestCase):
    def test_columns(self):
        cases=[(tuple((i*7)%32 for i in range(32)),0),(tuple(100000+i%7 for i in range(32)),1),
               (tuple(100000+i*12345 for i in range(64)),2),
               (tuple(100000 if i%2 else 123456789 for i in range(64)),3)]
        for values,mode in cases:
            data=c.encode_column(values,2**31-1)
            self.assertEqual(data[0],mode)
            col=c.Column(data,0,len(values),2**31-1)
            self.assertEqual(tuple(col.at(i) for i in range(len(values))),values)
            self.assertEqual(col.end,len(data))
            with self.assertRaises(ValueError):c.Column(data[:-1],0,len(values),2**31-1)
        for bad in (b'\xff\0',b'\0\x21',b'\0\1\x80',b'\3\0\0\0'):
            with self.assertRaises(ValueError):c.Column(bad,0,1,100)
    def test_exact_lookup(self):
        for k in (257,1024,4096):
            raw,ids,keys=fixture(6000,k);digest=hashlib.sha256(raw).digest();rng=random.Random(k)
            for old,info in w.candidates(raw):
                wire,meta=c.compact(old,len(raw));self.assertEqual(c.expand(wire,len(raw)),old)
                self.assertEqual(c.decode(wire,len(raw)),raw)
                view=c.View(wire,len(raw))
                with self.assertRaises(ValueError):view.record_at(0)
                self.assertEqual(view.verify(digest),digest)
                for i in (0,5999,view.stride-1,view.stride,*[rng.randrange(6000) for _ in range(50)]):
                    self.assertEqual(view.record_at(i),keys[ids[i]])
                with self.assertRaises(ValueError):view.verify(bytes(32))
                with self.assertRaises(ValueError):view.record_at(0)
                for bad in (wire[:-1],wire+b'\0',b'\0'*4+wire[4:]):
                    with self.assertRaises(ValueError):c.decode(bad,len(raw))
            for wire,info in c.candidates(raw):
                self.assertGreater(info['compact_index']['saved_bytes'],0)
    def test_empty_index(self):
        raw,_,_=fixture(257,257)
        old,_=w.candidates(raw,(4096,))[0]
        wire,meta=c.compact(old,len(raw));self.assertEqual(wire,old)
        self.assertEqual(c.decode(wire,len(raw)),raw)
        self.assertEqual(c.candidates(raw,(4096,)),[])


if __name__=='__main__':unittest.main()
