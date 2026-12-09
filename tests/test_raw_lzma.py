import lzma
import random
import struct
import unittest

import ghx
import ghx_lzma
import ghx_columns as c
import validate_ghx as v
from test_context import fixture_rows
from test_entropy import forced as force_entropy
from test_ieee import make_rows
import ghx_ieee as ieee


def forced(raw):
    f=c.transform(raw)
    count,*sizes=c.HEAD.unpack_from(f)
    head=bytearray();body=bytearray();c.put(head,count)
    pos=24;selected=0
    for n in sizes:
        data=f[pos:pos+n];pos+=n
        encoded=ghx_lzma.encode(data)
        codec=21 if len(encoded)<n else 0
        if not codec:encoded=data
        else:selected+=1
        head.extend((0,codec));c.put(head,n);c.put(head,len(encoded));body+=encoded
    assert selected
    return bytes(head+body)


def forced_plane():
    data=bytes(i%4 for i in range(512))
    raw=make_rows([ieee.render(0x3ff0000000000000|b,0) for b in data])
    packed=ghx_lzma.encode(data)
    assert len(packed)<len(data)
    numeric=bytearray((0,0,0,8,8,21));c.put(numeric,len(packed));numeric+=packed
    for p in range(1,8):
        b=(0x3ff0000000000000>>(8*p))&255
        if not b:numeric.append(0)
        else:
            numeric+=bytes((8,0));c.put(numeric,len(data));numeric+=bytes([b])*len(data)
    return raw,force_entropy(raw,numeric)


class RawLzmaTests(unittest.TestCase):
    def test_dictionary(self):
        for size,expected in ((1,4096),(4096,4096),(4097,8192),(8192,8192),(8193,16384),(8<<20,8<<20)):
            self.assertEqual(ghx_lzma.dictionary(size),expected)
        for size in (0,-1,(8<<20)+1):
            with self.assertRaises(ValueError):ghx_lzma.dictionary(size)

    def test_raw_stream(self):
        rng=random.Random(921)
        for data in (b"a",bytes(range(256)),bytes(4097),b"abcdexabcdey"*500,
                     bytes(rng.randrange(256) for _ in range(8201))):
            for preset in (3,6,6|lzma.PRESET_EXTREME):
                packed=ghx_lzma.encode(data,preset)
                for decode in (ghx_lzma.decode,v.inverse_raw_lzma):
                    self.assertEqual(decode(packed,len(data)),data)
                    for bad in (packed[:-1],packed+b"\0",packed+packed):
                        with self.assertRaises(ValueError):decode(bad,len(data))
                    for size in (0,len(data)+1):
                        with self.assertRaises(ValueError):decode(packed,size)
                    if len(data)>1:
                        with self.assertRaises(ValueError):decode(packed,len(data)-1)

    def test_modes_and_directory(self):
        raw=fixture_rows(500);f=c.transform(raw)
        payloads=[(21,b"\0"+ghx_lzma.encode(raw)),(21,b"\1"+struct.pack("<I",len(f))+ghx_lzma.encode(f)),
                  (22,forced(raw))]
        for codec,payload in payloads:
            for decode in (ghx.decompress,v.decode):
                self.assertEqual(decode(codec,payload,len(raw)),raw)
                for bad in (payload[:-1],payload+b"\0"):
                    with self.assertRaises(ValueError):decode(codec,bad,len(raw))
        for decode in (ghx.decompress,v.decode):
            for payload in (b"",b"\2",b"\1\0\0\0\0",b"\1"+struct.pack("<I",(8<<20)+1)+b"x"):
                with self.assertRaises(ValueError):decode(21,payload,len(raw))
            with self.assertRaises(ValueError):decode(20,payloads[-1][1],len(raw))

    def test_plane(self):
        raw,packed=forced_plane()
        for decode in (ghx.decompress,v.decode):
            self.assertEqual(decode(22,packed,len(raw)),raw)
            for codec in (18,20):
                with self.assertRaises(ValueError):decode(codec,packed,len(raw))

    def test_previous_profile(self):
        raw=fixture_rows(800)
        old_id,old=ghx.compress(raw,"v21-absolute")
        codec,payload=ghx.compress(raw,"absolute")
        self.assertLessEqual(old_id,20)
        self.assertLessEqual(len(payload),len(old))
        self.assertEqual(ghx.decompress(codec,payload,len(raw)),raw)
        self.assertEqual(v.decode(codec,payload,len(raw)),raw)


if __name__=="__main__":unittest.main()
