import random
import unittest
from ghx_split_temporal import transform, inverse, MASK

class TemporalTest(unittest.TestCase):
    def test_roundtrip(self):
        rng = random.Random(42)
        for words in ([], [0], [MASK,0,MASK,0], [5]*100,
                      list(range(0,10000,7)), [rng.getrandbits(64) for _ in range(1000)]):
            for order in range(3):
                residuals = list(transform(words, order))
                self.assertEqual(len(residuals), len(words))
                self.assertEqual(list(inverse(residuals, order)), words)

    def test_regular_grid(self):
        self.assertEqual(list(transform([0,5,10,15])), [0,5,0,0])

    def test_invalid(self):
        with self.assertRaises(ValueError):
            list(transform([-1]))
        with self.assertRaises(ValueError):
            list(inverse([MASK+1]))
