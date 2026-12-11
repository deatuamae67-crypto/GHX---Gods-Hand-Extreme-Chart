import hashlib
import random
import unittest
import ghx
import indexed_multisymbol_entropy_research as r

def fixture(k,n):
    rng=random.Random(921)
    ids=list(range(k))+[rng.randrange(k) for _ in range(n-k)]
    keys=[(i//64,b"[%d,1,0]"%i) for i in range(k)]
    raw=b"".join(ghx.RECORD.pack(keys[i][0],len(keys[i][1]))+keys[i][1] for i in ids)
    return raw,ids,keys

class IndexedMultisymbol(unittest.TestCase):
    def test_exact_lookup(self):
        for k in (3,17,256):
            raw,ids,keys=fixture(k,5000)
            digest=hashlib.sha256(raw).digest()
            rng=random.Random(k)
            options=r.candidates(raw)
            self.assertEqual(len(options),12)
            for wire,info in options:
                v=r.View(wire,len(raw))
                with self.assertRaises(ValueError):v.record_at(0)
                self.assertEqual(v.verify(digest),digest)
                self.assertEqual(v.rows,len(ids))
                self.assertEqual(r.decode(wire,len(raw)),raw)
                for i in (0,len(ids)-1,v.stride-1,v.stride,v.stride+1,*[rng.randrange(len(ids)) for _ in range(20)]):
                    self.assertEqual(v.record_at(i),keys[ids[i]])
                for i in (-1,len(ids),True,1.5):
                    with self.assertRaises(IndexError):v.record_at(i)
                with self.assertRaises(ValueError):v.verify(bytes(32))
                with self.assertRaises(ValueError):v.record_at(0)
                for bad in (wire[:-1],wire+b"\0",b"\0"*4+wire[4:],wire[:-1]+bytes([wire[-1]^128])):
                    with self.assertRaises(ValueError):r.decode(bad,len(raw))
    def test_short_and_ineligible(self):
        raw,_,_=fixture(3,3)
        for wire,m in r.candidates(raw):
            self.assertEqual(m["checkpoint_bytes"],0)
            self.assertEqual(r.decode(wire,len(raw)),raw)
        for k in (1,2,257):
            raw,_,_=fixture(k,300)
            self.assertEqual(r.candidates(raw),[])
        for bad in ((),(256,256),(1,)):
            with self.assertRaises(ValueError):r.candidates(raw,bad)
    def test_skewed_sub_bit(self):
        raw=b"".join(ghx.RECORD.pack(0,7)+b"[%d,1,0]"%i for i in [0,1,2]+[0]*19997)
        options=r.candidates(raw,(4096,))
        self.assertLess(min(len(w) for w,_ in options)*8,len(raw)//15)
if __name__=="__main__":unittest.main()
