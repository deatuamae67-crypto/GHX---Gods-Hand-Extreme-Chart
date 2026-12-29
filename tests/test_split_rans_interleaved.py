import random
import unittest
from ghx_split_rans_interleaved import encode,decode

class InterleavedTest(unittest.TestCase):
    def test_roundtrip(self):
        rng=random.Random(42)
        for n in (1,2,3,4,5,7,16,257,4096,65536):
            for data in (b"x"*n,bytes(i%256 for i in range(n)),
                         bytes(rng.randrange(256) for _ in range(n))):
                self.assertEqual(decode(encode(data),n),data)

    def test_invalid(self):
        data=bytes(range(256))*8
        coded=encode(data)
        for bad in (coded[:-1],coded+b"x",b"\x00\x00"+coded[2:]):
            with self.assertRaises(ValueError):
                decode(bad,len(data))
        with self.assertRaises(ValueError):
            encode(b"")
        with self.assertRaises(ValueError):
            decode(coded,0)
