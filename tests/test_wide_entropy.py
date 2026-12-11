import hashlib
import random
import unittest
import wide_entropy_research as w


def fixture(n,k,skewed=False):
    rng=random.Random(921+k);ids=list(range(k))
    ids.extend((rng.randrange(k) if not skewed or rng.randrange(100)==0 else 0) for _ in range(n-k))
    keys=[(i//1024,b'[%d,1,0]'%i) for i in range(k)]
    raw=b''.join(w.REC.pack(keys[i][0],len(keys[i][1]))+keys[i][1] for i in ids)
    return raw,ids,keys


class WideEntropy(unittest.TestCase):
    def test_roundtrip(self):
        for k in (257,1024,4096):
            raw,ids,keys=fixture(6000,k);digest=hashlib.sha256(raw).digest()
            options=w.candidates(raw);self.assertEqual(len(options),3)
            rng=random.Random(k)
            for wire,info in options:
                v=w.View(wire,len(raw))
                with self.assertRaises(ValueError):v.record_at(0)
                self.assertEqual(v.verify(digest),digest)
                self.assertEqual(w.decode(wire,len(raw)),raw)
                for i in (0,5999,v.stride-1,v.stride,*[rng.randrange(6000) for _ in range(50)]):
                    self.assertEqual(v.record_at(i),keys[ids[i]])
                with self.assertRaises(IndexError):v.record_at(6000)
                with self.assertRaises(ValueError):v.verify(bytes(32))
                with self.assertRaises(ValueError):v.record_at(0)
                for bad in (wire[:-1],wire+b'\0',b'\0'*4+wire[4:],wire[:-1]+bytes([wire[-1]^128])):
                    with self.assertRaises(ValueError):w.decode(bad,len(raw))
    def test_modes(self):
        for k in (257,1024,4096):
            f=w.normalize([1]*k);self.assertEqual(w.pack_models(f),(2,b''))
            self.assertEqual(w.unpack_models(2,b'',k),f)
            f=w.normalize([10000]+[1]*(k-1));mode,data=w.pack_models(f)
            self.assertEqual(mode,1);self.assertEqual(w.unpack_models(mode,data,k),f)
            for bad in (data[:-1],data+b'x'):
                with self.assertRaises(ValueError):w.unpack_models(1,bad,k)
    def test_ineligible(self):
        for k in (1,256,4097):
            raw,_,_=fixture(k,k);self.assertEqual(w.candidates(raw),[])

if __name__=='__main__':unittest.main()
