import random
import struct
import unittest
from ghx_split_rans_context_trial import encode,decode

class ContextRansTest(unittest.TestCase):
    def test_roundtrip(self):
        rng=random.Random(42)
        for n in (1,2,7,32,257,4096):
            for words in ([0]*n,list(range(n)),[2**64-1]*n,
                          [rng.getrandbits(64) for _ in range(n)]):
                raw=struct.pack("<"+"Q"*n,*words)
                self.assertEqual(decode(encode(raw),len(raw)),raw)

    def test_invalid(self):
        raw=bytes(range(256))
        coded=encode(raw)
        for bad in (coded[:-1],coded+b"x",bytes(32)+coded[32:],
                    struct.pack("<I",2**32-1)+coded[4:]):
            with self.assertRaises(ValueError):
                decode(bad,len(raw))
        for size in (0,7,9):
            with self.assertRaises(ValueError):
                decode(coded,size)
        for data in (b"",b"x"):
            with self.assertRaises(ValueError):
                encode(data)
