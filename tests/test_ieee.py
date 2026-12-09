import json
from contextlib import redirect_stdout
from io import StringIO
from decimal import Decimal
from pathlib import Path
import random
import struct
import tempfile
import unittest

import ghx
import ghx_binary
import ghx_columns as columns
import ghx_ieee as ieee
import validate_ghx as validator


def make_rows(tokens):
    return b"".join(struct.pack("<II",0,len(note))+note
                    for note in (b"["+t+b",0,0]" for t in tokens))


def forced(raw,numeric):
    source=columns.transform(raw)
    count,*sizes=columns.HEAD.unpack_from(source)
    streams=[];p=24
    for i,n in enumerate(sizes):
        streams.append(numeric if i==1 else source[p:p+n]);p+=n
    head=bytearray();columns.put(head,count)
    for i,data in enumerate(streams):
        head.extend((2 if i==1 else 0,0));columns.put(head,len(data));columns.put(head,len(data))
    return bytes(head)+b"".join(streams)


def exact_tokens(n=257):
    rng=random.Random(137)
    return [str(Decimal.from_float(i*3+rng.random()*2)).encode() for i in range(n)]


class IEEETests(unittest.TestCase):
    def test_exact_ieee_modes(self):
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
            for numeric in ieee.candidates(tokens):
                seen.add((numeric[1],numeric[2]))
                payload=forced(raw,numeric)
                for decode in (ghx.decompress,validator.decode):
                    self.assertEqual(decode(17,payload,len(raw)),raw)
                    with self.assertRaises(ValueError):
                        decode(16,payload,len(raw))
                    for bad in (payload[:-1],payload+b"\0"):
                        with self.assertRaises(ValueError):
                            decode(17,bad,len(raw))
            self.assertEqual(seen,{(p,m) for p in range(4) for m in range(4)})

    def test_reject_rounding_and_noncanonical_lexemes(self):
        for token in (b"0.1",b"1.0",b"1e0",b"-0.00",b"NaN",b"Infinity",
                      b"1e9999",b"0.12345678901234567890123456789"):
            self.assertIsNone(ieee.words([token]))
        self.assertEqual(ieee.words([b"-0"]), (0,[1<<63]))
        raw=make_rows([b"0"])
        bad_word=bytearray(b"\0\0\2")
        columns.put(bad_word,0x7ff0000000000000)
        for numeric in (bytes(bad_word),b"\2\0\0\0",b"\0\0\3\4",
                        b"\0\0\0\x41",b"\0\0\0\1\x80",b"\0\0\1\x09"):
            for decode in (ghx.decompress,validator.decode):
                with self.assertRaises(ValueError):
                    decode(17,forced(raw,numeric),len(raw))

    def test_high_precision_profile(self):
        tokens=exact_tokens(2500)
        raw=make_rows(tokens)
        raw+=make_rows(tokens[-1:]*2)
        old_id,old=ghx.compress(raw,"v12-absolute")
        new_id,new=ghx.compress(raw,"v13-absolute")
        self.assertLessEqual(old_id,16)
        self.assertEqual(new_id,17)
        self.assertLess(len(new),len(old))
        self.assertEqual(ghx.decompress(new_id,new,len(raw)),raw)
        self.assertEqual(validator.decode(new_id,new,len(raw)),raw)

    def test_existing_thr_benchmark(self):
        from test_thr import fixture
        from thr_benchmark import real_thr
        with tempfile.TemporaryDirectory() as tmp:
            src=Path(tmp)/"source.thr"
            fixture(src)
            stdout=StringIO()
            with redirect_stdout(stdout):
                real_thr(src,0,100)
            reports=[json.loads(line) for line in stdout.getvalue().splitlines()]
            self.assertFalse(reports[0]["comparable_to_selected_part"])
            self.assertEqual(reports[0]["notes_selected_part"],3)
            self.assertTrue(all(r["notes"]==3 and r["verified"] for r in reports[1:]))

    def test_pack_through_full_container(self):
        tokens=exact_tokens(500)
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/"src.json";dst=root/"result.ghx"
            src.write_bytes(b'{"song":{"notes":[{"sectionNotes":['+
                            b",".join(b"["+t+b",0,0]" for t in tokens)+b"]}]}}")
            ghx.pack(src,dst,"absolute",indexed=True)
            self.assertEqual(ghx.verify(dst,src),len(tokens))
            self.assertEqual(validator.validate(dst)["actual_notes"],len(tokens))


if __name__=="__main__":
    unittest.main()
