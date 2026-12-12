import hashlib
import random
import unittest
import wide_context_entropy_research as w
import compact_context_models_research as c
import small_sparse_entropy_research as s


def debruijn(order):
    a=[0]*(4*order);out=[]
    def visit(t,p):
        if t>order:
            if order%p==0:out.extend(a[1:p+1])
        else:
            a[t]=a[t-p];visit(t+1,p)
            for j in range(a[t-p]+1,4):
                a[t]=j;visit(t+1,t)
    visit(1,1);return out


def fixture(n,kind):
    rng=random.Random(921)
    if kind in ('order2','order3'):
        cycle=debruijn(int(kind[-1]));k=4;ids=[cycle[i%len(cycle)] for i in range(n)]
    elif kind=='binary-rare':
        k=2;ids=[0,1]+[int(rng.randrange(1000)==0) for _ in range(n-2)]
    elif kind=='alternating':
        k=2;ids=[i%2 for i in range(n)]
    elif kind=='random64':
        k=64;ids=list(range(k))+[rng.randrange(k) for _ in range(n-k)]
    elif kind=='uniform256':
        k=256;ids=list(range(k))+[rng.randrange(k) for _ in range(n-k)]
    else:raise ValueError('fixture')
    keys=[(0,b'[%d,1,0]'%i) for i in range(k)]
    raw=b''.join(w.REC.pack(0,len(keys[i][1]))+keys[i][1] for i in ids)
    return raw,ids,keys


class SmallSparseEntropy(unittest.TestCase):
    def test_model_modes(self):
        for k in (2,4,256):
            single=w.normalize([1]+[0]*(k-1));empty=(0,)*k
            self.assertIn(b'\x07\0',c.table_options(single,[],small=True))
            self.assertEqual(c.unpack_models(b'\x07\0'+b'\x04'*3,k,4,small=True),(single,empty,empty,empty))
            models=(single,single,empty,empty)
            fm,stored,plain,modes=c.pack_models(models,small=True)
            self.assertEqual(c.unpack_models(plain,k,4,small=True),models)
        with self.assertRaises(ValueError):c.unpack_models(b'\x07\0'+b'\x04'*3,257,4)
        for bad in (b'\x07',b'\x07\x02',b'\x03\0',b'\x04\x04'):
            with self.assertRaises(ValueError):c.unpack_models(bad,2,1,small=True)
    def test_columns(self):
        for values in ((0,)*20,(8388608,)*20,tuple(range(20)),tuple(123456789+i for i in range(20))):
            wire=s.encode_column(values);col=s.Column(wire,0,len(values),2**31-1)
            self.assertEqual(tuple(col.at(i) for i in range(len(values))),values);self.assertEqual(col.end,len(wire))
            with self.assertRaises(ValueError):s.Column(wire[:-1],0,len(values),2**31-1)
        for bad in (b'\x21',b'\x80\0\0\0\0',b'\x01\x80'):
            with self.assertRaises(ValueError):s.Column(bad,0,1,100)
    def test_roundtrip(self):
        for kind in ('binary-rare','alternating','order2','order3','random64','uniform256'):
            raw,ids,keys=fixture(5000,kind);digest=hashlib.sha256(raw).digest();rng=random.Random(921)
            options=s.candidates(raw,(256,4096));self.assertEqual(len(options),8)
            for wire,info in options:
                view=s.View(wire,len(raw));self.assertEqual(view.verify(digest),digest);self.assertEqual(s.decode(wire,len(raw)),raw)
                for i in (0,4999,view.stride-1,view.stride,*[rng.randrange(5000) for _ in range(15)]):
                    self.assertEqual(view.record_at(i),keys[ids[i]])
                with self.assertRaises(ValueError):view.verify(bytes(32))
                with self.assertRaises(ValueError):view.record_at(0)
                for bad in (wire[:-1],wire+b'\0',b'\0'*4+wire[4:],wire[:10]+b'\x04'+wire[11:]):
                    with self.assertRaises(ValueError):s.decode(bad,len(raw))
    def test_ineligible(self):
        for k in (1,257):
            raw=b''.join(w.REC.pack(0,len(note))+note for note in (b'[%d,1,0]'%i for i in range(k)))
            self.assertEqual(s.candidates(raw),[])
        raw,_,_=fixture(2,'alternating');options=s.candidates(raw,(4096,))
        self.assertEqual(len(options),4)
        for wire,_ in options:self.assertEqual(s.decode(wire,len(raw)),raw)

if __name__=='__main__':unittest.main()
