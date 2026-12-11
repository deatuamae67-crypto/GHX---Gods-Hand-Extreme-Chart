import random
import unittest
import ghx
import indexed_binary_entropy_research as old
import compact_entropy_index_research as r

def raw(ids):
    keys=((0,b"[0,1,0]"),(2,b"[1,1,0]"))
    return b"".join(ghx.RECORD.pack(keys[i][0],len(keys[i][1]))+keys[i][1] for i in ids)

class CompactIndex(unittest.TestCase):
    def test_exact_access_and_cost(self):
        rng=random.Random(921)
        ids=bytes([0,1]+[int(rng.randrange(100)==0) for _ in range(5001)])
        source=raw(ids)
        for wire,m in old.candidates(source):
            payload,meta=r.compact(wire,len(source))
            view=r.View(payload,len(source))
            self.assertLess(len(payload),len(wire))
            self.assertEqual(meta["saved_bytes"],len(wire)-len(payload))
            self.assertEqual(meta["checkpoint_bytes"],(view.width*view.count+7)//8)
            self.assertEqual(view.verify(),source)
            reference=old.View(wire,len(source));reference.verify()
            for i in (0,view.stride-1,view.stride,view.stride+1,len(ids)-1,*[rng.randrange(len(ids)) for _ in range(20)]):
                self.assertEqual(view.record_at(i),reference.record_at(i))
            for bad in (payload[:-1],payload+b"\0",b"\0"*4+payload[4:],
                        payload[:-1]+bytes([payload[-1]^128])):
                with self.assertRaises(ValueError):r.decode(bad,len(source))
            with self.assertRaises(ValueError):r.decode(payload,len(source)-1)
            for i in (-1,len(ids),True,1.5):
                with self.assertRaises(IndexError):view.record_at(i)
    def test_immutable_and_short(self):
        source=raw(bytes([0,1]))
        for wire,_ in old.candidates(source):
            payload,meta=r.compact(wire,len(source));self.assertEqual(meta["checkpoint_count"],0)
            buf=bytearray(payload);view=r.View(buf,len(source))
            with self.assertRaises(ValueError):view.record_at(0)
            view.verify();buf[:]=b"\0"*len(buf)
            self.assertEqual(view.record_at(1),(2,b"[1,1,0]"))
            self.assertEqual(r.decode(payload,len(source)),source)
        self.assertEqual(r.candidates(raw(bytes(100))),[])
    def test_bit_layout(self):
        # Direct field packing with zero-width offset and both contexts.
        for ctx in (0,1):
            stream=b"\0"*4
            points=old.POINT.pack(r.L,4,0)+old.POINT.pack(r.L*256-1,4,1)
            packed=r.pack_points(points,stream,ctx)
            self.assertEqual(len(packed),(2*(31+ctx)+7)//8)
            self.assertEqual(int.from_bytes(packed,"little")&((1<<31)-1),r.L)
        for bad in (old.POINT.pack(r.L-1,4,0),old.POINT.pack(r.L,5,0),b"\0"):
            with self.assertRaises(ValueError):r.pack_points(bad,b"\0"*4,0)
if __name__=="__main__":unittest.main()
