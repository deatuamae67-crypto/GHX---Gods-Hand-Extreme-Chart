import hashlib
import unittest
import explicit_id_profile_research as e
import extended_explicit_id_research as x
import compact_explicit_dictionary_research as d
import compact_explicit_header_research as h
from test_explicit_id_profile import fixture


class CompactExplicitHeader(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try: x.zstd(); x.brotli()
        except RuntimeError as exc: raise unittest.SkipTest(str(exc))

    def test_roundtrip(self):
        for k, kind in ((1,'cycle'),(2,'cycle'),(3,'rare'),(256,'uniform'),(4096,'rare')):
            raw,ids,keys=fixture(5003,k,kind); digest=hashlib.sha256(raw).digest()
            for parent,_ in d.candidates(raw,(256,4096,65536)):
                wire=h.compact(parent,len(raw));v=h.View(wire,len(raw));old=d.View(parent,len(raw))
                self.assertEqual(h.expand(wire,len(raw)),parent)
                self.assertEqual(wire[v.header_size:],parent[e.HEAD.size:])
                self.assertLess(v.header_size,e.HEAD.size)
                self.assertEqual(v.verify(digest),digest);self.assertEqual(h.decode(wire,len(raw)),raw)
                self.assertEqual(v.data,old.data);self.assertEqual(v.directory,old.directory)
                stats=v.audit();self.assertEqual(stats['payload_bytes'],stats['header_bytes']+stats['dictionary_bytes']+stats['directory_bytes']+stats['stored_page_bytes'])
                for p in range(v.pages):
                    self.assertEqual([e.id_at(v.page(p),i,v.width) for i in range(v.page_count(p))],ids[p*v.stride:p*v.stride+v.page_count(p)])
                for i in (0,255,256,4095,4096,len(ids)-1):self.assertEqual(v.record_at(i),keys[ids[i]])
                with self.assertRaises(ValueError):d.View(wire,len(raw))
                with self.assertRaises(ValueError):v.verify(bytes(32))
                with self.assertRaises(ValueError):v.record_at(0)

    def test_bad_header(self):
        raw,_,_=fixture(513,3,'cycle');parent,_=d.candidates(raw,(256,))[0]
        wire=h.compact(parent,len(raw));v=h.View(wire,len(raw))
        for bad in (wire[:-1],wire+b'x',b'GHE5'+wire[4:],wire[:5]+b'\xff'+wire[6:],
                    wire[:6]+b'\x83\x00'+wire[7:],wire[:6]+b'\x00'+wire[7:],
                    wire[:6]+b'\xff'*4+b'\x10'+wire[7:],wire[:6]+d.varint(4097)+wire[7:]):
            with self.assertRaises(ValueError):h.decode(bad,len(raw))
        for i in range(v.header_size):
            with self.assertRaises(ValueError):h.View(wire[:i],len(raw))

if __name__=='__main__':unittest.main()
