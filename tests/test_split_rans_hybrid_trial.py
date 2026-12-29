import random
import struct
import unittest
from ghx_split_rans_hybrid_trial import encode, decode

class HybridTest(unittest.TestCase):
    def test_roundtrip(self):
        rng=random.Random(42)
        for n in (1,7,8,9,31,32,257,4096):
            for raw in (bytes(n), bytes([255])*n,
                        bytes(i%256 for i in range(n)),
                        bytes(rng.randrange(256) for _ in range(n))):
                self.assertEqual(decode(encode(raw),n),raw)

    def test_all_contexts(self):
        rng=random.Random(43)
        raw=bytes(rng.randrange(256) for _ in range(8192))
        coded=encode(raw)
        self.assertEqual(coded[0],32)
        self.assertEqual(decode(coded,len(raw)),raw)

    def test_invalid(self):
        raw=bytes(range(256))*8
        coded=encode(raw)
        for bad in (b"", bytes([0])+coded[1:], bytes([33])+coded[1:],
                    coded[:-1],coded+b"x",coded[:1]+bytes([32])+coded[2:],
                    coded[:2]+struct.pack("<I",0xffffffff)+coded[6:]):
            with self.assertRaises(ValueError):
                decode(bad,len(raw))
        for size in (0,len(raw)+1,(8<<20)+1):
            with self.assertRaises(ValueError):
                decode(coded,size)
        with self.assertRaises(ValueError):
            encode(b"")
