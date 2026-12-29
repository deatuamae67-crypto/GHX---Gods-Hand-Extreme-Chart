import random
import unittest
from ghx_split_algebra import bitplanes, lifting, MASK

class AlgebraTest(unittest.TestCase):
    def test_roundtrip(self):
        rng = random.Random(42)
        for n in (0,1,2,3,7,63,64,65,257):
            for words in ([MASK]*n, list(range(n)), [rng.getrandbits(64) for _ in range(n)]):
                for f in (bitplanes,lifting):
                    encoded = f(words)
                    self.assertEqual(len(encoded),n)
                    self.assertEqual(f(encoded,inverse=True),words)

    def test_planes(self):
        self.assertEqual(bitplanes([1,1]),[3,0])

    def test_invalid(self):
        for f in (bitplanes,lifting):
            with self.assertRaises(ValueError):
                f([-1])
