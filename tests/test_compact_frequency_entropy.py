import hashlib
import random
import struct
import unittest
import ghx
import compact_frequency_entropy_research as r
import indexed_multisymbol_entropy_research as indexed
import multisymbol_entropy_research as multi

class CompactFrequencyEntropy(unittest.TestCase):
    def test_all_modes(self):
        k=4;p=12;scale=1<<p
        models=[
            (b"\0"+struct.pack("<3H",1,2,3),(1,2,3,4090),None),
            (b"\1\2"+bytes((0b100100,)),(1,2,3,4090),None),
            (b"\2"+struct.pack("<H",1)+b"\0"+struct.pack("<H",4092),(4093,1,1,1),None),
            (b"\3",(1,2,3,4090),(1,2,3,4090)),
            (b"\4",(1024,)*4,None),
            (b"\5"+struct.pack("<3H",2,1,2047)+bytes((0b00001100,)),(1,1,2047,2047),None),
        ]
        for wire,model,previous in models:
            self.assertEqual(r.unpack_model(wire,0,k,p,previous),(model,len(wire)))
            self.assertEqual(r.unpack_model(r.pack_model(model,p,previous),0,k,p,previous)[0],model)
            with self.assertRaises(ValueError):r.unpack_model(wire[:-1],0,k,p,previous)
        for bad in (b"\xff",b"\3",b"\1\x11",b"\0"+bytes(6),
                    b"\2"+struct.pack("<H",5),
                    b"\2"+struct.pack("<H",2)+b"\0\1\0\0\1\0",
                    b"\1\2"+bytes((0b11100100,)),
                    b"\5"+struct.pack("<3H",2,2047,1)+b"\x0c"):
            with self.assertRaises(ValueError):r.unpack_model(bad,0,k,p)
    def test_normalization_and_cost(self):
        rng=random.Random(921)
        for k in (3,17,256):
            for p in (12,16):
                for counts in ([0]*k,[100000]+[0]*(k-1),[rng.randrange(100) for _ in range(k)]):
                    model=multi.normalize(counts,p)
                    wire=r.pack_model(model,p)
                    self.assertLess(len(wire),2*k)
                    self.assertEqual(r.unpack_model(wire,0,k,p),(model,len(wire)))
                    self.assertEqual(r.pack_model(model,p,model),b"\3")
        model=multi.normalize([100000]+[0]*255,12)
        self.assertLessEqual(len(r.pack_model(model,12)),6)
    def test_payload_identity(self):
        for k in (3,17,256):
            rng=random.Random(k);ids=list(range(k))+[rng.randrange(k) for _ in range(5000-k)]
            notes=[b"[%d,1,0]"%i for i in range(k)]
            raw=b"".join(ghx.RECORD.pack(0,len(notes[i]))+notes[i] for i in ids)
            digest=hashlib.sha256(raw).digest()
            for wire,info in indexed.candidates(raw):
                payload,meta=r.compact(wire,len(raw))
                self.assertEqual(r.expand(payload,len(raw)),wire)
                self.assertGreater(meta["saved_bytes"],0)
                view=r.View(payload,len(raw))
                self.assertEqual(view.verify(digest),digest)
                self.assertEqual(r.decode(payload,len(raw)),raw)
                for i in (0,len(ids)-1,view.stride-1,view.stride,*[rng.randrange(len(ids)) for _ in range(20)]):
                    self.assertEqual(view.record_at(i),(0,notes[ids[i]]))
                with self.assertRaises(ValueError):view.verify(bytes(32))
                with self.assertRaises(ValueError):view.record_at(0)
                for bad in (payload[:-1],payload+b"\0",b"\0"*4+payload[4:]):
                    with self.assertRaises(ValueError):r.decode(bad,len(raw))
            self.assertTrue(r.candidates(raw,(4096,)))
if __name__=="__main__":unittest.main()
