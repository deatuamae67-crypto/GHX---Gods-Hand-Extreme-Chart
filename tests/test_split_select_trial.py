import random
import unittest
from ghx_split_select_trial import SampledSelect

class SelectTest(unittest.TestCase):
    def test_positions(self):
        rng=random.Random(42)
        for positions in ([],[0],[7,8],list(range(1000)),
                          [i*257 for i in range(100)],
                          sorted(rng.sample(range(10000),500))):
            bits=positions[-1]+1 if positions else 0
            raw=bytearray((bits+7)//8)
            for p in positions:
                raw[p//8]|=1<<(p%8)
            index=SampledSelect(raw,bits)
            self.assertEqual(index.count,len(positions))
            self.assertEqual([index[i] for i in range(index.count)],positions)
            with self.assertRaises(IndexError):
                index[index.count]
            with self.assertRaises(IndexError):
                index[-1]

    def test_span_boundary(self):
        for gap in (255,256,257):
            positions=[7]+list(range(8,38))+[7+gap]
            bits=positions[-1]+1
            raw=bytearray((bits+7)//8)
            for p in positions:
                raw[p//8]|=1<<(p%8)
            index=SampledSelect(raw,bits)
            self.assertEqual([index[i] for i in range(32)],positions)
            self.assertEqual(bool(index.sparse),gap>=256)

    def test_invalid(self):
        for data,bits in ((b"\x80",7),(b"",1),(b"\x00",0)):
            with self.assertRaises(ValueError):
                SampledSelect(data,bits)
