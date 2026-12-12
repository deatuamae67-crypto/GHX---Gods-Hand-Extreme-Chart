import hashlib
import io
import random
import unittest
import compact_global_ordinal_research as g
from compact_global_ordinal_benchmark import points, measure


class CompactGlobalOrdinal(unittest.TestCase):
    def make(self,counts,stride=256):
        binding=dict(total=sum(counts),blocks=len(counts),source_size=2**40+7,source_hash=bytes(32),record_hash=b'r'*32)
        expected=list(points(counts,stride));out=io.BytesIO()
        report=g.write_index(out,iter(expected),stride=stride,**binding)
        wire=out.getvalue();self.assertEqual(report['index_bytes'],len(wire))
        return wire,expected,binding

    def test_roundtrip(self):
        rng=random.Random(921)
        for counts in ([],[1],[100000],[4096]*129,[rng.randrange(1,8192) for _ in range(300)]):
            for stride in g.STRIDES:
                wire,expected,binding=self.make(counts,stride)
                v=g.View(io.BytesIO(wire),len(wire))
                with self.assertRaises(ValueError):v.locator(0)
                v.verify(iter(expected),**binding)
                for i,item in enumerate(expected):self.assertEqual(v.locator(i),g.ENTRY.unpack(item))
                with self.assertRaises(ValueError):v.locator(len(expected))
                with self.assertRaises(ValueError):v.verify(iter(expected),**dict(binding,source_hash=b'x'*32))
                self.assertFalse(v.verified)

    def test_page_modes(self):
        for rows in ([(0,0)],[(i,2*i) for i in range(256)],[(2**40+i,2**48+i*4096) for i in range(256)],[(0,0)]*256):
            raw=b''.join(g.ENTRY.pack(*p) for p in rows)
            for compact in (False,True):self.assertEqual(g.decode_page(g.encode_page(raw,compact=compact),len(rows),compact=compact),rows)
            self.assertLessEqual(len(g.encode_page(raw)),len(g.encode_page(raw,compact=False)))
        for bad in (b'\5\x80\0\0\0\0',b'\5'+g.varint(g.LIMIT)+b'\0\1\0',b'\5\0\0\0\0\0',b'\5\xff'*10):
            with self.assertRaises(ValueError):g.decode_page(bad,2)
        for x in (0,127,128,2**32,2**63,g.LIMIT):self.assertEqual(g.read_var(io.BytesIO(g.varint(x)).read),x)
        for x in (-1,g.LIMIT+1,True):
            with self.assertRaises(ValueError):g.varint(x)

    def test_tampering(self):
        wire,expected,binding=self.make([4096]*129)
        for bad in (wire[:-1],wire+b'x',b'GHO2'+wire[4:],wire[:4]+b'\xff'+wire[5:],wire[:-1]+bytes([wire[-1]^1])):
            with self.assertRaises(ValueError):g.View(io.BytesIO(bad),len(bad)).verify(expected,**binding)
        v=g.View(io.BytesIO(wire),len(wire));bad=bytearray(wire)
        bad[v.header_size]^=1;bad[-32:]=hashlib.sha256(bad[:-32]).digest()
        with self.assertRaises(ValueError):g.View(io.BytesIO(bad),len(bad)).verify(expected,**binding)
        for wrong in (expected[:-1],expected+[expected[-1]],expected[:1]+[g.ENTRY.pack(1,1)]+expected[2:]):
            with self.assertRaises(ValueError):v.verify(wrong,**binding)
            self.assertFalse(v.verified)
        # Corrupt unused directory padding, with a recomputed hash.
        if max(0,v.pages-1)*v.width%8:
            bad=bytearray(wire);bad[-33]|=128;bad[-32:]=hashlib.sha256(bad[:-32]).digest()
            with self.assertRaises(ValueError):g.View(io.BytesIO(bad),len(bad))

    def test_size_comparison(self):
        for counts in ([],[100000],[8192]*128):
            for stride in g.STRIDES:
                stats=measure(counts,stride);self.assertLess(stats['index_bytes'],stats['gho2_bytes'])

if __name__=='__main__':unittest.main()
