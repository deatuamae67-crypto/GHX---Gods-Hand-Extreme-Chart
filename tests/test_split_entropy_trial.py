import random
import unittest
from ghx_split_entropy_trial import encode, decode
from ghx_split_transform_trial import choose

class EntropyTrialTest(unittest.TestCase):
    def test_roundtrip(self):
        rng = random.Random(42)
        for words in ([],[1],[0]*256,list(range(256)),
                      [rng.getrandbits(64) for _ in range(128)]):
            block=encode(words)
            self.assertEqual(decode(block),words)
            self.assertLessEqual(len(block),1+len(choose(words)))

    def test_invalid(self):
        for block in (b"",b"\xff"+bytes(10),b"\x01"+bytes(5)):
            with self.assertRaises(ValueError):
                decode(block)
