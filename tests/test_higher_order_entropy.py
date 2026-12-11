"""Synthetic fixtures only. Cycles construct inputs, never encoded opcodes."""
import hashlib
import random
import unittest
import ghx
import higher_order_entropy_research as h

def debruijn(order):
    a=[0]*(4*order);out=[]
    def visit(t,p):
        if t>order:
            if order%p==0:out.extend(a[1:p+1])
        else:
            a[t]=a[t-p];visit(t+1,p)
            for j in range(a[t-p]+1,4):
                a[t]=j;visit(t+1,t)
    visit(1,1)
    return out

def fixture(n,kind):
    rng=random.Random(921)
    if kind in ("order2","order3"):
        cycle=debruijn(int(kind[-1]))
        ids=[cycle[i%len(cycle)] for i in range(n)]
        k=4
    elif kind=="random64":
        k=64;ids=list(range(k))+[rng.randrange(k) for _ in range(n-k)]
    elif kind=="skewed":
        k=3;ids=[0,1,2]+[rng.randrange(1,3) if rng.randrange(100)==0 else 0 for _ in range(n-3)]
    else:raise ValueError("fixture")
    keys=[(0,b"[%d,1,0]"%i) for i in range(k)]
    raw=b"".join(ghx.RECORD.pack(0,len(keys[i][1]))+keys[i][1] for i in ids)
    return raw,ids,keys

class HigherOrderEntropy(unittest.TestCase):
    def test_histories(self):
        self.assertEqual(list(h.histories(bytes([0,1,2,3,1]),2)),[0,0,1,6,11])
        self.assertEqual(list(h.histories(bytes([0,1,2,3,1]),3)),[0,0,1,6,27])
        for order in (2,3):
            cycle=debruijn(order);self.assertEqual(len(cycle),4**order)
            extended=cycle+cycle[:order-1]
            self.assertEqual(len({tuple(extended[i:i+order]) for i in range(len(cycle))}),4**order)
    def test_all_configs_and_queries(self):
        for kind in ("order2","order3","random64","skewed"):
            raw,ids,keys=fixture(5000,kind);digest=hashlib.sha256(raw).digest()
            rng=random.Random(921);options=h.candidates(raw)
            self.assertEqual(len(options),9)
            for wire,info in options:
                v=h.View(wire,len(raw))
                with self.assertRaises(ValueError):v.record_at(0)
                self.assertEqual(v.verify(digest),digest)
                self.assertEqual(h.decode(wire,len(raw)),raw)
                for i in (0,len(ids)-1,v.stride-1,v.stride,v.stride+1,*[rng.randrange(len(ids)) for _ in range(25)]):
                    self.assertEqual(v.record_at(i),keys[ids[i]])
                for i in (-1,len(ids),True,1.5):
                    with self.assertRaises(IndexError):v.record_at(i)
                with self.assertRaises(ValueError):v.verify(bytes(32))
                with self.assertRaises(ValueError):v.record_at(0)
                for bad in (wire[:-1],wire+b"\0",b"\0"*4+wire[4:],wire[:-1]+bytes([wire[-1]^128])):
                    with self.assertRaises(ValueError):h.decode(bad,len(raw))
    def test_sub_bit_context(self):
        raw,_,_=fixture(20000,"order2")
        options=h.candidates(raw,(4096,))
        self.assertLess(min(len(w) for w,_ in options)*8,20000)
        raw,_,_=fixture(20000,"order3")
        options=h.candidates(raw,(4096,))
        self.assertLess(min(m["entropy_stream_bytes"] for _,m in options if m["order"]==3)*8,20000)
    def test_ineligible(self):
        for k in (1,2,257):
            raw=b"".join(ghx.RECORD.pack(0,len(note))+note for note in (b"[%d,1,0]"%i for i in range(k)))
            self.assertEqual(h.candidates(raw),[])
        raw,_,_=fixture(3,"order2") # may have fewer than three symbols
        for bad in ((),(256,256),(1,)):
            with self.assertRaises(ValueError):h.candidates(raw,bad)
if __name__=="__main__":unittest.main()
