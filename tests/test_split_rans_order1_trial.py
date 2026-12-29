import random
import struct
import unittest
from ghx_split_rans_order1_trial import encode, decode

class OrderOneTest(unittest.TestCase):
    def test_roundtrip(self):
        rng = random.Random(42)
        for n in (1, 2, 15, 16, 257, 4096):
            for raw in (bytes(n), bytes([255])*n,
                        bytes(i%256 for i in range(n)),
                        bytes(rng.randrange(256) for _ in range(n))):
                self.assertEqual(decode(encode(raw), n), raw)

    def test_all_transitions(self):
        raw = bytes(v for a in range(256) for b in range(256) for v in (a,b))
        self.assertEqual(decode(encode(raw), len(raw)), raw)

    def test_malformed(self):
        raw = bytes(range(256))
        coded = encode(raw)
        for bad in (coded[:-1], coded+b"x", bytes(128)+coded[128:],
                    struct.pack("<I", 2**32-1)+coded[4:]):
            with self.assertRaises(ValueError):
                decode(bad, len(raw))
        for size in (0, len(raw)+1, (8<<20)+1):
            with self.assertRaises(ValueError):
                decode(coded, size)
        with self.assertRaises(ValueError):
            encode(b"")
