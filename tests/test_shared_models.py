import random
import unittest
import ghx
import shared_models_research as r
import shared_models_inverse as independent

class SharedModelTests(unittest.TestCase):
    def test_partition(self):
        def all_partitions(mask):
            if not mask:
                yield ();return
            first=mask&-mask;sub=mask
            while sub:
                if sub&first:
                    for tail in all_partitions(mask^sub):yield (sub,)+tail
                sub=(sub-1)&mask
        candidates=list(all_partitions(31));self.assertEqual(len(candidates),52)
        rng=random.Random(17)
        for _ in range(50):
            groups={m:(rng.randrange(1,100),0,b"") for m in range(1,32)}
            expected=min((sum(groups[m][0] for m in masks),masks) for masks in candidates)
            self.assertEqual(r.partition(groups),expected)
    def test_roundtrip(self):
        raw=bytearray()
        for i in range(400):
            note=b'[0,1,0,"same"]' if i%31 else b'[-0.000,2,1E-20,{"a":"b,c"}]'
            raw.extend(ghx.RECORD.pack(i//200,len(note)));raw.extend(note)
        raw=bytes(raw)
        for mode in r.MODES:
            for shared in (False,True):
                packed,_=r.encode(raw,mode,shared)
                self.assertEqual(r.decode(packed,len(raw)),raw)
                self.assertEqual(independent.decode(packed,len(raw)),raw)
                for bad in (packed[:-1],packed+b"\0",bytes([3])+packed[1:]):
                    for fn in (r.decode,independent.decode):
                        with self.assertRaises(ValueError):fn(bad,len(raw))
    def test_context_roundtrip(self):
        note=b'[1,2,3,"type"]';raw=(ghx.RECORD.pack(0,len(note))+note)*100
        packed,_=r.encode(raw,2,True,True)
        self.assertEqual(r.decode(packed,len(raw)),raw)
        self.assertEqual(independent.decode(packed,len(raw)),raw)
if __name__=="__main__":unittest.main()
