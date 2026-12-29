import random
import unittest
from ghx_split_elias_trial import encode_offsets,EliasOffsets

class EliasTest(unittest.TestCase):
    def test_roundtrip(self):
        rng=random.Random(42)
        for lengths in ([],[1],[1]*100,[2**64-1],[1,2**64-2],
                        [rng.randrange(1,100000) for _ in range(1000)]):
            raw=encode_offsets(lengths)
            index=EliasOffsets(raw,sum(lengths))
            self.assertEqual(index.count,len(lengths))
            offset=0
            for i,length in enumerate(lengths):
                self.assertEqual(index.span(i),(offset,length))
                offset+=length
            self.assertEqual(index.offset(len(lengths)),offset)

    def test_invalid(self):
        raw=encode_offsets([3,5,7])
        for damaged in (raw[:-1],raw+b"x",raw[:4]+b"\xff"+raw[5:]):
            with self.assertRaises(ValueError):
                EliasOffsets(damaged,15)
        with self.assertRaises(ValueError):
            EliasOffsets(raw,16)
        with self.assertRaises(IndexError):
            EliasOffsets(raw,15).span(3)
