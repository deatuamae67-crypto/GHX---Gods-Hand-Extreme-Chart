import hashlib
import random
import unittest
import zlib
import ghx
import compact_dictionary_entropy_research as r
import compact_frequency_entropy_research as f
import indexed_multisymbol_entropy_research as indexed

class CompactDictionaryEntropy(unittest.TestCase):
    def test_dictionary_modes(self):
        keys=[b"\0"*4+b'[123456789,1,0,"common metadata '+str(i).encode()+b'"]' for i in range(256)]
        raw=r.serialize(keys);front=r.front_encode(keys)
        for mode,body in enumerate((raw,front,zlib.compress(raw),zlib.compress(front))):
            wire=r.DICT.pack(mode,len(raw),len(body))+body
            self.assertEqual(r.unpack_dictionary(wire+b"suffix",0,len(keys),len(raw)),(raw,len(wire)))
            with self.assertRaises(ValueError):r.unpack_dictionary(wire[:-1],0,len(keys),len(raw))
        wire=r.pack_dictionary(keys)
        self.assertLess(len(wire),len(raw)//4)
        self.assertEqual(r.unpack_dictionary(wire,0,len(keys),len(raw)),(raw,len(wire)))
        for mode,body in ((0,raw+b"x"),(1,front+b"x"),(2,zlib.compress(raw+b"x")),
                          (2,zlib.compress(raw)+b"x"),(3,zlib.compress(front+b"x")),
                          (3,zlib.compress(b"x"*(len(raw)+4*len(keys)+1))),
                          (1,b"\x81\x00"+front[1:]),(1,b"\x01"+front[1:]),(255,raw)):
            bad=r.DICT.pack(mode,len(raw),len(body))+body
            with self.assertRaises(ValueError):r.unpack_dictionary(bad,0,len(keys),len(raw))
        for mode,body in ((0,r.serialize([keys[0]]*3)),(1,r.front_encode([keys[0]]*3))):
            n=len(r.serialize([keys[0]]*3))
            with self.assertRaises(ValueError):r.unpack_dictionary(r.DICT.pack(mode,n,len(body))+body,0,3,n)
        # Shared prefix crossing a multibyte varint boundary.
        keys=[b"\0"*4+b"x"*1000+bytes([i]) for i in range(3)]
        self.assertEqual(r.front_decode(r.front_encode(keys),3,len(r.serialize(keys))),keys)
    def test_payload_identity(self):
        for k in (3,17,256):
            rng=random.Random(921+k)
            ids=list(range(k))+[rng.randrange(k) for _ in range(6000-k)]
            notes=[b'[123456789,1,0,"common metadata '+str(i).encode()+b'"]' for i in range(k)]
            raw=b"".join(ghx.RECORD.pack(0,len(notes[i]))+notes[i] for i in ids)
            digest=hashlib.sha256(raw).digest()
            for original,_ in indexed.candidates(raw,(256,4096)):
                parent,_=f.compact(original,len(raw))
                wire,meta=r.compact(parent,len(raw))
                self.assertEqual(r.expand(wire,len(raw)),parent)
                self.assertEqual(r.decode(wire,len(raw)),raw)
                view=r.View(wire,len(raw));self.assertEqual(view.verify(digest),digest)
                for i in (0,len(ids)-1,view.stride-1,view.stride,*[rng.randrange(len(ids)) for _ in range(20)]):
                    self.assertEqual(view.record_at(i),(0,notes[ids[i]]))
                with self.assertRaises(ValueError):view.verify(bytes(32))
                with self.assertRaises(ValueError):view.record_at(0)
                for bad in (wire[:-1],wire+b"\0",b"\0"*4+wire[4:]):
                    with self.assertRaises(ValueError):r.decode(bad,len(raw))
            self.assertTrue(r.candidates(raw,(4096,)))
if __name__=="__main__":unittest.main()
