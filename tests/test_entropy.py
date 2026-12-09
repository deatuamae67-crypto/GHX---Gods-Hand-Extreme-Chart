from decimal import Decimal
import random
import struct
import unittest
import zlib
import ghx_mixed
import ghx_rans

import ghx
import ghx_binary
import ghx_columns as c
import ghx_entropy as entropy
import ghx_ieee as ieee
import validate_ghx as validator
from test_ieee import exact_tokens, make_rows


def forced(raw,numeric):
    source=c.transform(raw)
    count,*sizes=c.HEAD.unpack_from(source)
    streams=[];pos=24
    for i,n in enumerate(sizes):
        streams.append(numeric if i==1 else source[pos:pos+n]);pos+=n
    head=bytearray();c.put(head,count)
    for i,data in enumerate(streams):
        head.extend((3 if i==1 else 0,0));c.put(head,len(data));c.put(head,len(data))
    return bytes(head)+b"".join(streams)


def forced_models():
    # Test each permitted byte codec as a plane, not merely as a whole block.
    # IEEE words have only the low byte nonconstant; all values are finite.
    data=bytes((i%8)*17 for i in range(2048))
    words=[0x3ff0000000000000|b for b in data]
    raw=make_rows([ieee.render(w,0) for w in words])
    models=[(0,data),(1,zlib.compress(data,9)),(9,ghx_rans.encode(data)),
            (12,ghx_mixed.context_encode(data))]
    if ghx.zstd is not None:
        models.append((7,ghx.zstd.ZstdCompressor(write_checksum=True).compress(data)))
    for codec,packed in models:
        assert len(packed)<=len(data)
        numeric=bytearray((0,0,0,8,8,codec));c.put(numeric,len(packed));numeric+=packed
        # Six intervening bytes of the constant exponent word, then top byte.
        for p in range(1,8):
            b=(0x3ff0000000000000>>(8*p))&255
            if not b:numeric.append(0)
            else:
                numeric+=bytes((8,0));c.put(numeric,len(data));numeric+=bytes([b])*len(data)
        yield codec,raw,forced(raw,numeric)


class EntropyTests(unittest.TestCase):
    def test_force_plane_models(self):
        for codec,raw,payload in forced_models():
            for decode in (ghx.decompress,validator.decode):
                self.assertEqual(decode(18,payload,len(raw)),raw,codec)


    def test_six_predictors_exact(self):
        words=[0,1,2,(1<<52)-1,1<<52,0x3fb999999999999a,
               0x7fefffffffffffff,0x8000000000000000,0x8000000000000001,
               0xbfb999999999999a,0xffefffffffffffff]
        rng=random.Random(137)
        words.extend(x for x in (rng.getrandbits(64) for _ in range(260))
                     if (x>>52)&2047!=2047)
        for style in (0,1):
            tokens=[ieee.render(w,style) for w in words]
            raw=make_rows(tokens)
            seen=set()
            for numeric in entropy.candidates(tokens,ghx.zstd):
                seen.add(numeric[1])
                payload=forced(raw,numeric)
                for decode in (ghx.decompress,validator.decode):
                    self.assertEqual(decode(18,payload,len(raw)),raw)
                    with self.assertRaises(ValueError):
                        decode(17,payload,len(raw))
                    for bad in (payload[:-1],payload+b"\0"):
                        with self.assertRaises(ValueError):
                            decode(18,bad,len(raw))
            self.assertEqual(seen,set(range(6)))

    def test_plane_choices(self):
        # Zero, constant, small alphabet, and full-byte data.
        for data in (bytes(257),bytes([7])*257,bytes(i%4 for i in range(257)),
                     bytes(i%256 for i in range(257))):
            entry=entropy.encode_plane(data,ghx.zstd)
            cur=c.Cursor(entry);w=cur.take(1)[0]
            if not w:restored=bytes(len(data))
            else:
                codec=cur.take(1)[0];n=cur.var()
                raw=ghx.decompress(codec,cur.take(n),(len(data)*w+7)//8)
                restored=bytes(ghx_binary.unbits(c.Cursor(raw),len(data),w))
            self.assertTrue(cur.done())
            self.assertEqual(restored,data)

    def test_malformed_planes(self):
        raw=make_rows([b"0"])
        for numeric in (b"\x02\0\0\0",b"\0\x06\0\0",b"\0\0\x40\0",
                        b"\0\0\x3f\x02",b"\0\0\0\1\x09",
                        b"\0\0\0\1\1\x12\1\0",b"\0\0\0\1\1\0\1\x80",
                        b"\0\0\x3f\1\x02\0\1\x02"):
            for decode in (ghx.decompress,validator.decode):
                with self.assertRaises(ValueError):
                    decode(18,forced(raw,numeric),len(raw))

    def test_frozen_profile_and_selection(self):
        tokens=exact_tokens(1500)
        raw=make_rows(tokens)
        old_id,old=ghx.compress(raw,"v13-absolute")
        new_id,new=ghx.compress(raw,"absolute")
        self.assertLessEqual(old_id,17)
        self.assertLessEqual(len(new),len(old))
        self.assertEqual(ghx.decompress(new_id,new,len(raw)),raw)
        self.assertEqual(validator.decode(new_id,new,len(raw)),raw)
        forced_payload=forced(raw,min(entropy.candidates(tokens,ghx.zstd),key=len))
        self.assertEqual(validator.decode(18,forced_payload,len(raw)),raw)


if __name__=="__main__":
    unittest.main()
