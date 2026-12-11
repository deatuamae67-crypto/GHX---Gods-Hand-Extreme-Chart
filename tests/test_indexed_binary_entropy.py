import random
import unittest
import ghx
import indexed_binary_entropy_research as r
import binary_symbol_entropy_research as b

def raw(ids):
    keys=((0,b"[0,1,0]"),(2,b"[1,1,0]"))
    return b"".join(ghx.RECORD.pack(keys[i][0],len(keys[i][1]))+keys[i][1] for i in ids)

class IndexedEntropy(unittest.TestCase):
    def test_lookup_and_verification(self):
        rng=random.Random(921)
        ids=bytes([0,1]+[int(rng.randrange(100)==0) for _ in range(5001)])
        source=raw(ids)
        options=r.candidates(source)
        self.assertEqual(len(options),12)
        for wire,m in options:
            view=r.View(wire,len(source))
            with self.assertRaises(ValueError):view.record_at(0)
            self.assertEqual(view.verify(),source)
            stride=m["checkpoint_stride"]
            self.assertEqual(m["checkpoint_bytes"],((len(ids)-1)//stride)*9)
            self.assertEqual(view.rows,len(ids))
            indices={0,len(ids)-1,stride-1,stride,stride+1}
            indices.update(rng.randrange(len(ids)) for _ in range(24))
            for i in indices:
                self.assertEqual(view.record_at(i),((0,b"[0,1,0]"),(2,b"[1,1,0]"))[ids[i]])
            for i in (-1,len(ids),True,1.5):
                with self.assertRaises(IndexError):view.record_at(i)
            for bad in (wire[:-1],wire+b"\0",b"\0"*4+wire[4:],wire[:-1]+bytes([wire[-1]^1])):
                with self.assertRaises(ValueError):r.decode(bad,len(source))
            with self.assertRaises(ValueError):r.decode(wire,len(source)-1)
    def test_short_and_singleton(self):
        source=raw(bytes([0,1]))
        for wire,m in r.candidates(source):
            self.assertEqual(m["checkpoint_bytes"],0)
            self.assertEqual(r.decode(wire,len(source)),source)
        self.assertEqual(r.candidates(raw(bytes(100))),[])
        for bad in ((),(256,256),(1,)):
            with self.assertRaises(ValueError):r.candidates(source,bad)

if __name__=="__main__":unittest.main()
