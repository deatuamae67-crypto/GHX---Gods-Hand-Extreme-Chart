import random
import unittest
import adaptive_entropy_index_research as r
import compact_entropy_index_research as compact
import indexed_binary_entropy_benchmark as fixtures

class AdaptiveEntropyIndex(unittest.TestCase):
    def test_column_modes(self):
        cases=[
            ([i%2 for i in range(100)],1,0),
            ([1000000+i%3 for i in range(100)],2**31-1,1),
            ([100+17*i+i%2 for i in range(100)],2**31-1,2),
            ([1000000 if i%2 else 2000000000 for i in range(100)],2**31-1,3),
            ([0]*100,1,0),
        ]
        for values,limit,mode in cases:
            wire=r.encode_column(values,limit)
            self.assertEqual(wire[0],mode)
            c=r.Column(wire,0,len(values),limit)
            self.assertEqual(c.end,len(wire))
            self.assertEqual([c.at(i) for i in range(len(values))],values)
            for i in (-1,len(values),True):
                with self.assertRaises(ValueError):c.at(i)
            with self.assertRaises(ValueError):r.Column(wire[:-1],0,len(values),limit)
    def test_lookup_and_rejection(self):
        raw,ids,keys=fixtures.fixture(6000,"skewed")
        rng=random.Random(921)
        for wire,_ in compact.candidates(raw):
            payload,meta=r.adapt(wire,len(raw))
            view=r.View(payload,len(raw))
            with self.assertRaises(ValueError):view.record_at(0)
            self.assertEqual(view.verify(),raw)
            self.assertEqual(meta["saved_bytes"],len(wire)-len(payload))
            indices=[0,view.stride-1,view.stride,len(ids)-1]+[rng.randrange(len(ids)) for _ in range(20)]
            for i in indices:self.assertEqual(view.record_at(i),keys[ids[i]])
            for bad in (payload[:-1],payload+b"\0",b"\0"*4+payload[4:]):
                with self.assertRaises(ValueError):r.decode(bad,len(raw))
            with self.assertRaises(ValueError):r.decode(payload,len(raw)-1)
        for payload,m in r.candidates(raw):
            self.assertGreater(m["adaptive_index"]["saved_bytes"],0)
            self.assertEqual(r.decode(payload,len(raw)),raw)
    def test_redundant_metadata_and_empty_index(self):
        raw,ids,keys=fixtures.fixture(2,"alternating")
        for wire,_ in compact.candidates(raw):
            payload,meta=r.adapt(wire,len(raw))
            self.assertEqual(meta["checkpoint_count"],0)
            self.assertEqual(payload,wire)
            self.assertEqual(r.decode(payload,len(raw)),raw)
        # Repeated checkpoint metadata may be represented in zero bits
        # per index item; this is never used for the note symbol stream.
        wire=r.encode_column([123456]*100,2**31-1)
        c=r.Column(wire,0,100,2**31-1)
        self.assertEqual(c.width,0)
        self.assertEqual(c.at(99),123456)
if __name__=="__main__":unittest.main()
