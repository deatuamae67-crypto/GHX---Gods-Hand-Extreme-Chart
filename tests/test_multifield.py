"""Independent exact reconstruction for all sixteen codec 25 modes."""
import random
import struct
import unittest
import zlib

import ghx
import ghx_cross
import validate_ghx


def choose(data):
    return min(((0,data),(1,zlib.compress(data,9))),key=lambda x:len(x[1]))


def make_notes(kind,n):
    rng=random.Random(921)
    clocks={}
    previous=0
    types=("A","K","R")
    for i in range(n):
        lane=rng.randrange(8)
        kind_id=rng.randrange(len(types))
        # Large, unrelated base values, with a small per-context change.
        # Each record is explicitly present in the input.
        ctx=(lane,kind_id) if kind=="typed" else (lane,previous)
        if kind=="irregular":
            time=i*125+rng.randrange(125)
            sustain=rng.randrange(65536)
        else:
            if ctx not in clocks:
                clocks[ctx]=rng.randrange(10**8,10**11)
            clocks[ctx]+=rng.randrange(1,5)
            time=clocks[ctx]
            sustain=(lane+1)*10000019+(kind_id if kind=="typed" else previous)*1234567+rng.randrange(4)
        yield [time,lane,sustain,types[kind_id]]
        previous=lane


def fixture(n=500):
    raw=bytearray()
    for i,note in enumerate(make_notes("typed",n)):
        data=ghx.encode_json(note).encode()
        raw+=struct.pack("<II",i//250,len(data))+data
    return bytes(raw)


def exotic():
    raw=bytearray()
    for i in range(20):
        for note in (b'[1.234567890123456789,999999999999999999999,0]',
                     b'[-0.000,-1,1.00,"x",{"a":[1,2],"b":"c,d"}]',
                     b'[1E-20,2,100000000000000000000000,"\\u00e1"]',
                     '[1.000,2,-0.00,"á"]'.encode(),
                     b'[0,3,0,"same"]',b'[0,3,0,"same"]'):
            raw+=struct.pack("<II",i//10,len(note))+note
    return bytes(raw)


class MultiFieldTests(unittest.TestCase):
    def test_context_hash(self):
        for mode in range(16):
            for lane,tail,prior in ((b"2",b',"A"',7),(b"-123",b"",0),(b"3",b',{"x":"a,b"}',12)):
                seq=lane+(b"\xff"+tail if mode&4 else b"")+(bytes([prior]) if mode&8 else b"")
                h=2166136261
                for x in seq:h=((h^x)*16777619)%2**32
                h^=h>>16;h=(h*0x85ebca6b)%2**32;h^=h>>13
                expected=(h^(h>>8)^(h>>24))%256
                self.assertEqual(ghx_cross.combined_context(lane,tail,prior,mode),expected)
        distinct={ghx_cross.combined_context(str(lane).encode(),b"",ord(str(prior))%16,8)
                  for lane in range(8) for prior in range(8)}
        self.assertGreaterEqual(len(distinct),48)

    def test_all_modes_and_legacy(self):
        for raw in (fixture(),exotic()):
            for mode in range(16):
                packed=ghx_cross.encode(raw,mode,choose,True)
                for decoder in (ghx.decompress,validate_ghx.decode):
                    self.assertEqual(decoder(25,packed,len(raw)),raw)
                    for bad in (packed[:-1],packed+b"\0",bytes([16])+packed[1:]):
                        with self.assertRaises((ValueError,zlib.error)):decoder(25,bad,len(raw))
                    if mode>3:
                        with self.assertRaises(ValueError):decoder(19,packed,len(raw))
            for mode in range(4):
                packed=ghx_cross.encode(raw,mode,choose)
                self.assertEqual(ghx.decompress(19,packed,len(raw)),raw)
                self.assertEqual(validate_ghx.decode(19,packed,len(raw)),raw)

    def test_profile(self):
        raw=fixture(600)
        previous,old=ghx.compress(raw,"v25-absolute")
        codec,payload=ghx.compress(raw,"absolute")
        self.assertLessEqual(previous,24)
        self.assertLessEqual(len(payload),len(old))
        self.assertEqual(ghx.decompress(codec,payload,len(raw)),raw)
        self.assertEqual(validate_ghx.decode(codec,payload,len(raw)),raw)


if __name__=="__main__":unittest.main()
