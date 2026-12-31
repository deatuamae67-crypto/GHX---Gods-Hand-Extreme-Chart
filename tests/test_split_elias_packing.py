import random
import struct
import unittest
from itertools import accumulate
from ghx_split_elias_trial import encode_offsets, EliasOffsets

def reference(lengths):
    values = [0, *accumulate(lengths)]
    n, total = len(values), values[-1]
    low = max(0, (total//n).bit_length()-1)
    lows = bytearray((n*low+7)//8)
    highs = bytearray(((total>>low)+n+7)//8)
    for i, v in enumerate(values):
        for j in range(low):
            if (v>>j)&1:
                k = i*low+j
                lows[k//8] |= 1<<(k%8)
        k = (v>>low)+i
        highs[k//8] |= 1<<(k%8)
    return struct.pack("<IBQ", n, low, total)+lows+highs

class PackingTests(unittest.TestCase):
    def test_reference(self):
        rng = random.Random(42)
        cases = [[], [1], [1]*17, [(1<<64)-1]]
        cases += [[rng.randrange(1, 1<<width) for _ in range(17)]
                  for width in range(1, 59)]
        for lengths in cases:
            with self.subTest(lengths=lengths):
                actual = encode_offsets(lengths)
                self.assertEqual(actual, reference(lengths))
                index = EliasOffsets(actual, sum(lengths))
                offset = 0
                for i, length in enumerate(lengths):
                    self.assertEqual(index.span(i), (offset, length))
                    offset += length
