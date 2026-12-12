import hashlib
import random
import unittest
import wide_context_entropy_research as w


def fixture(n,k,kind):
    rng=random.Random(921+k);ids=list(range(k))
    while len(ids)<n:
        if kind=='uniform':s=rng.randrange(k)
        elif kind=='skewed':s=rng.randrange(k) if rng.randrange(100)==0 else 0
        elif kind=='contextual':
            group=(ids[-1]%4+1)%4
            s=group+4*rng.randrange((k-1-group)//4+1)
        elif kind=='order2':
            group=(ids[-1]%4+ids[-2]%4+1)%4
            s=group+4*rng.randrange((k-1-group)//4+1)
        else:raise ValueError('fixture')
        ids.append(s)
    keys=[(i//1024,b'[%d,1,0]'%i) for i in range(k)]
    raw=b''.join(w.REC.pack(keys[i][0],len(keys[i][1]))+keys[i][1] for i in ids)
    return raw,ids,keys


class WideContextEntropy(unittest.TestCase):
    def test_sparse_models(self):
        counts=[0]*257;counts[256]=1
        f=w.normalize(counts);self.assertEqual(f[256],65536);self.assertEqual(sum(f),65536)
        empty=w.normalize([0]*257);self.assertEqual(sum(empty),0)
        wire=w.pack_models((f,empty));self.assertEqual(w.unpack_models(wire,257,2),(f,empty))
        for bad in (wire[:-1],wire+b'x',b'\xff\xff'+wire[2:]):
            with self.assertRaises(ValueError):w.unpack_models(bad,257,2)
    def test_exact_lookup(self):
        for k,kind in ((257,'uniform'),(1024,'contextual'),(4096,'order2'),(257,'skewed')):
            raw,ids,keys=fixture(6000,k,kind);digest=hashlib.sha256(raw).digest();rng=random.Random(k)
            options=w.candidates(raw);self.assertEqual(len(options),6)
            for wire,info in options:
                v=w.View(wire,len(raw))
                with self.assertRaises(ValueError):v.record_at(0)
                self.assertEqual(v.verify(digest),digest);self.assertEqual(w.decode(wire,len(raw)),raw)
                for i in (0,5999,v.stride-1,v.stride,*[rng.randrange(6000) for _ in range(25)]):
                    self.assertEqual(v.record_at(i),keys[ids[i]])
                with self.assertRaises(ValueError):v.verify(bytes(32))
                with self.assertRaises(ValueError):v.record_at(0)
                for bad in (wire[:-1],wire+b'\0',b'\0'*4+wire[4:],wire[:10]+b'\x03'+wire[11:]):
                    with self.assertRaises(ValueError):w.decode(bad,len(raw))
    def test_ineligible(self):
        for k in (1,256,4097):
            raw,_,_=fixture(k,k,'uniform');self.assertEqual(w.candidates(raw),[])


if __name__=='__main__':unittest.main()
