import random
import struct
import unittest
import zlib
from ghx_split_transform_trial import choose, decode, MAX_WORDS

class TransformTrialTest(unittest.TestCase):
    def test_roundtrip(self):
        rng = random.Random(42)
        for words in ([], [0], [9]*1000, list(range(0,10000,7)),
                      [rng.getrandbits(64) for _ in range(1000)]):
            block = choose(words)
            self.assertEqual(decode(block), words)
            baseline = 5 + len(zlib.compress(b"".join(struct.pack("<Q",w) for w in words)))
            self.assertLessEqual(len(block), baseline)

    def test_limits(self):
        with self.assertRaises(ValueError):
            choose(range(MAX_WORDS+1))
        with self.assertRaises(ValueError):
            decode(bytes([0])+struct.pack("<I",MAX_WORDS+1))
        with self.assertRaises(ValueError):
            decode(choose([1,2])+b"extra")
        with self.assertRaises(ValueError):
            decode(bytes([0])+struct.pack("<I",1)+zlib.compress(bytes(10000)))
