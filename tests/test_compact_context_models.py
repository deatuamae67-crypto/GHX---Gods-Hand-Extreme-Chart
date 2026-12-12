import hashlib
import random
import unittest
import wide_context_entropy_research as w
import compact_context_models_research as c
from test_wide_context_entropy import fixture


class CompactContextModels(unittest.TestCase):
    def test_all_modes(self):
        k=257
        a=w.normalize([5,2,1]+[0]*(k-3));b=w.normalize([2,5,1]+[0]*(k-3))
        u=w.normalize([1,1,1]+[0]*(k-3));empty=(0,)*k
        models=(a,a,b,u);choices=[c.table_options(f,models[:j]) for j,f in enumerate(models)]
        covered=set()
        for j,opts in enumerate(choices):
            for opt in opts:
                tables=[min(o,key=len) for o in choices];tables[j]=opt
                wire=b''.join(tables);self.assertEqual(c.unpack_models(wire,k,4),models)
                covered.add(opt[0])
        self.assertEqual(c.unpack_models(b'\x04'*4,k,4),(empty,)*4);covered.add(4)
        self.assertEqual(covered,set(range(7)))
        for malformed in (b'\x03\0'+b'\x04'*3,b'\xff'+b'\x04'*3,b'\x04'*5,b'\x04'*3,
                          b'\x01'+bytes(33)+b'\0'+b'\x04'*3,
                          b'\x05'+bytes(32)+b'\x80'+b'\x04'*3):
            with self.assertRaises(ValueError):c.unpack_models(malformed,k,4)
    def test_payload(self):
        for k,kind in ((257,'uniform'),(1024,'contextual'),(4096,'order2'),(257,'skewed')):
            raw,ids,keys=fixture(6000,k,kind);digest=hashlib.sha256(raw).digest();rng=random.Random(k)
            for parent,info in w.candidates(raw,(256,4096)):
                wire,meta=c.compact(parent,len(raw));v=c.View(wire,len(raw));old=w.View(parent,len(raw))
                self.assertEqual(v.models,old.models);self.assertEqual(v.stream,old.stream);self.assertEqual(v.index,old.index)
                self.assertEqual(v.verify(digest),digest);self.assertEqual(c.decode(wire,len(raw)),raw)
                for i in [0,len(ids)-1,v.stride-1,v.stride]+[rng.randrange(len(ids)) for _ in range(20)]:
                    self.assertEqual(v.record_at(i),keys[ids[i]])
                with self.assertRaises(ValueError):v.verify(bytes(32))
                with self.assertRaises(ValueError):v.record_at(0)
                for bad in (wire[:-1],wire+b'\0',b'\0'*4+wire[4:]):
                    with self.assertRaises(ValueError):c.decode(bad,len(raw))
    def test_candidate_gate(self):
        raw,_,_=fixture(6000,257,'contextual')
        for wire,info in c.candidates(raw,(4096,)):
            self.assertGreater(info['compact_models']['saved_bytes'],0)
            self.assertEqual(c.decode(wire,len(raw)),raw)

if __name__=='__main__':unittest.main()
