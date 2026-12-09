"""Shared static rANS models: exact bytes, strict framing and profile regression."""
import random
import struct
import unittest
import zlib

import ghx
import ghx_binary as b
import ghx_columns as c
import ghx_preset as p
import ghx_rans
import validate_ghx as v


def fixture(n=360):
    rng=random.Random(921)
    result=bytearray()
    for i in range(n):
        note=f'[{i*4+rng.randrange(4)},{rng.randrange(4)},{rng.randrange(8)},"{chr(65+rng.randrange(26))}"]'.encode()
        result+=struct.pack("<II",0,len(note))+note
    return bytes(result)


def forced(raw):
    f=c.transform(raw)
    count,*sizes=c.HEAD.unpack_from(f)
    head=bytearray();body=bytearray();c.put(head,count)
    pos=24;selected=0
    for n in sizes:
        data=f[pos:pos+n];pos+=n
        encoded=min((p.encode(data,i) for i in range(8)),key=lambda x:len(x))
        codec=26 if len(encoded)<n else 0
        if codec:selected+=1
        else:encoded=data
        head.extend((0,codec));c.put(head,n);c.put(head,len(encoded));body+=encoded
    assert selected
    return b.compact_directory(bytes(head+body))


class PresetTests(unittest.TestCase):
    def test_all_models(self):
        rng=random.Random(918)
        for model in range(8):
            freq=p.frequencies(model)
            self.assertEqual(len(freq),256)
            self.assertEqual(sum(freq),4096)
            self.assertGreater(min(freq),0)
            for data in (b"\0",bytes(range(256)),bytes(1200),
                         bytes(rng.randrange(256) for _ in range(333)),
                         bytes(rng.randrange(4) for _ in range(999))):
                packed=p.encode(data,model)
                for decoder in (p.decode,v.inverse_preset):
                    self.assertEqual(decoder(packed,len(data)),data)
                    for bad in (packed[:-1],packed+b"\0",b"\x08"+packed[1:],
                                packed[:1]+bytes(4)+packed[5:]):
                        with self.assertRaises(ValueError):decoder(bad,len(data))
                    with self.assertRaises(ValueError):decoder(packed,0)

    def test_preset_smaller_than_table_on_short_stream(self):
        rng=random.Random(277)
        data=bytes(rng.randrange(16) for _ in range(160))
        previous=ghx_rans.encode(data)
        packed=p.best(data,len(previous))
        self.assertIsNotNone(packed)
        self.assertLess(len(packed),len(previous))
        self.assertEqual(p.decode(packed,len(data)),data)
        self.assertIsNone(p.best(data,5))

    def test_compact_directory_and_compatibility(self):
        raw=fixture();packed=forced(raw)
        for decoder in (ghx.decompress,v.decode):
            self.assertEqual(decoder(26,packed,len(raw)),raw)
            with self.assertRaises(ValueError):decoder(24,packed,len(raw))
            for bad in (packed[:-1],packed+b"\0"):
                with self.assertRaises((ValueError,zlib.error)):decoder(26,bad,len(raw))
        f=c.transform(raw)
        old=b.encode(raw,f,lambda d:(0,d))
        new=b.preset_directory(old,ghx.decompress,p.best)
        self.assertLess(len(new),len(b.compact_directory(old)))
        self.assertEqual(ghx.decompress(26,new,len(raw)),raw)
        self.assertEqual(v.decode(26,new,len(raw)),raw)

    def test_profile(self):
        raw=fixture()
        previous,old=ghx.compress(raw,"v26-absolute")
        codec,payload=ghx.compress(raw,"absolute")
        self.assertLessEqual(previous,25)
        self.assertLessEqual(len(payload),len(old))
        self.assertEqual(ghx.decompress(codec,payload,len(raw)),raw)
        self.assertEqual(v.decode(codec,payload,len(raw)),raw)


if __name__=="__main__":unittest.main()
