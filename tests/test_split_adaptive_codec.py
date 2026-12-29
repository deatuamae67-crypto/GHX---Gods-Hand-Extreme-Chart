import random
import unittest
from ghx_split_adaptive_predictor import Predictor
from ghx_split_adaptive_codec import encode,decode

class AdaptiveTest(unittest.TestCase):
    def test_predictor(self):
        a,b=Predictor(),Predictor()
        rng=random.Random(42)
        for bit in [0]*4096+[1]*4096+[rng.randrange(2) for _ in range(8192)]:
            p=a.predict()
            self.assertEqual(p,b.predict())
            self.assertTrue(1<=p<=65535)
            a.update(bit)
            b.update(bit)
        self.assertEqual(a.weights,b.weights)
        self.assertEqual(a.index,2048)
        self.assertTrue(all(32<=w<=2048 for w in a.weights))

    def test_roundtrip(self):
        rng=random.Random(43)
        for n in (1,8,31,257,4096):
            for raw in (bytes(n),bytes([255])*n,bytes(i%256 for i in range(n)),
                        bytes(rng.randrange(256) for _ in range(n))):
                coded=encode(raw)
                self.assertEqual(decode(coded,n),raw)
                self.assertEqual(encode(raw),coded)

    def test_invalid(self):
        raw=bytes(range(256))
        coded=encode(raw)
        for bad in (b"",coded[:-1],coded+b"x",b"\x01"+coded[1:]):
            with self.assertRaises(ValueError):
                decode(bad,len(raw))
        with self.assertRaises(ValueError):
            encode(b"")
        with self.assertRaises(ValueError):
            decode(coded,0)
