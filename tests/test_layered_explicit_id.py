import hashlib
import random
import unittest
import explicit_id_profile_research as e
import layered_explicit_id_research as g
from test_explicit_id_profile import fixture


class LayeredExplicitID(unittest.TestCase):
    def test_codecs_and_layers(self):
        raw = bytes(65536)
        layers = 0
        for i in g.CODECS:
            middle = g.encode_single(i, raw)
            self.assertEqual(g.unpack(i, middle, len(raw)), raw)
            for j in g.CODECS:
                if j == i:
                    continue
                wire = e.U32.pack(len(middle)) + g.encode_single(j, middle)
                if len(wire) < len(middle):
                    mode = i | (j << 4)
                    self.assertEqual(g.unpack(mode, wire, len(raw)), raw)
                    for bad in (wire[:-1], wire+b'x', bytes(4)+wire[4:], e.U32.pack(len(raw))+wire[4:]):
                        with self.assertRaises(ValueError):
                            g.unpack(mode, bad, len(raw))
                    layers += 1
            for bad in (middle[:-1], middle+b'x'):
                with self.assertRaises(ValueError):
                    g.unpack(i, bad, len(raw))
        self.assertGreater(layers, 0)
        for mode in (5, 16, 17, 255):
            with self.assertRaises(ValueError):
                g.unpack(mode, b'12345', 20)

    def test_profile(self):
        for k, kind in ((1,'cycle'),(2,'cycle'),(3,'rare'),(256,'uniform'),(4096,'rare')):
            raw, ids, keys = fixture(5003,k,kind)
            digest = hashlib.sha256(raw).digest()
            for wire, meta in g.candidates(raw,(256,4096,65536)):
                v = g.View(wire,len(raw)); self.assertEqual(v.verify(digest),digest)
                self.assertEqual(g.decode(wire,len(raw)),raw)
                self.assertEqual(meta['explicit_ids'],len(ids))
                self.assertEqual(meta['logical_id_bits'],len(ids)*max(1,(k-1).bit_length()))
                for p in range(v.pages):
                    page = v.page(p)
                    self.assertEqual([e.id_at(page,i,v.width) for i in range(v.page_count(p))],ids[p*v.stride:p*v.stride+v.page_count(p)])
                for i in (0,255,256,len(ids)-1):
                    self.assertEqual(v.record_at(i),keys[ids[i]])
                with self.assertRaises(ValueError):
                    v.verify(bytes(32))
                with self.assertRaises(ValueError):
                    v.record_at(0)
                for bad in (wire[:-1],wire+b'x',b'GHE1'+wire[4:]):
                    with self.assertRaises(ValueError):
                        g.decode(bad,len(raw))
                with self.assertRaises(ValueError):
                    e.decode(wire,len(raw))

    def test_selection(self):
        for k,kind in ((1,'cycle'),(2,'uniform'),(1024,'rare')):
            raw,_,_=fixture(5003,k,kind)
            old = {m['stride']:len(w) for w,m in e.candidates(raw)}
            for wire,m in g.candidates(raw,e.STRIDES):
                self.assertLessEqual(len(wire),old[m['stride']])

if __name__ == '__main__':
    unittest.main()
