import json
from pathlib import Path
import random
import struct
import tempfile
import unittest
import zlib

import ghx
import ghx_binary as binary
import ghx_columns as columns
import validate_ghx as validator


def make_rows(tokens):
    return b"".join(struct.pack("<II",0,len(note))+note
                    for note in (b"["+t+b",0,0]" for t in tokens))


def forced(raw,numeric):
    count,*sizes=columns.HEAD.unpack_from(columns.transform(raw))
    source=columns.transform(raw)
    streams=[];p=24
    for i,n in enumerate(sizes):
        streams.append(numeric if i==1 else source[p:p+n]);p+=n
    head=bytearray();columns.put(head,count)
    for i,data in enumerate(streams):
        head.extend((int(i==1),0));columns.put(head,len(data));columns.put(head,len(data))
    return bytes(head)+b"".join(streams)


class BinaryTests(unittest.TestCase):
    def test_exact_numeric_modes(self):
        cases=[
            [b"0",b"0.125",b"-1.25",b"-1.000",b"1.50"]*51+[b"0.000"],
            [b"1.00",b"-2.00",b"0.00"]*45,
            [str(i*125).encode() for i in range(257)],
            [b"-1000000000000000000",b"1000000000000000000"]*67,
        ]
        for tokens in cases:
            raw=make_rows(tokens)
            seen=set()
            for candidate in binary.numeric_candidates(tokens):
                seen.add((candidate[2],candidate[3]))
                payload=forced(raw,candidate)
                for decode in (ghx.decompress,validator.decode):
                    self.assertEqual(decode(16,payload,len(raw)),raw)
                    for bad in (payload[:-1],payload+b"\x00"):
                        with self.assertRaises(ValueError):
                            decode(16,bad,len(raw))
            self.assertTrue({(o,m) for o in range(4) for m in (0,2)}<=seen)
            self.assertIn((0,1),seen)

    def test_fallback_and_malformed(self):
        for token in (b"-0.00",b"1E-20",b"0.123456789012345",b"1000000000000000001"):
            self.assertEqual(list(binary.numeric_candidates([token])),[])
        raw=make_rows([b"0"])
        for bad in (b"\x00\x00\x00\x00\x00\x00", # zero common factor
                    b"\x00\x00\x00\x00\x01\x41", # width >64
                    b"\x00\x00\x00\x00\x01\x01\x80", # nonzero bit padding
                    b"\x00\x00\x00\x01\x01\x00"+b"\x00"*17, # excessive Rice quotient
                    b"\x00\x01\x00\x00\x01\x01\x00"): # invalid original scale
            payload=forced(raw,bad)
            for decode in (ghx.decompress,validator.decode):
                with self.assertRaises(ValueError):
                    decode(16,payload,len(raw))

    def test_profile_and_independent_verification(self):
        rng=random.Random(921)
        notes=[[i*8+rng.randrange(8),rng.randrange(8),rng.randrange(1000)]
               for i in range(3000)]
        notes.extend([notes[-1],notes[-1]])
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/"src.json";old=root/"old.ghx";new=root/"new.ghx"
            src.write_text(json.dumps({"song":{"notes":[{"sectionNotes":notes}]}}),encoding="utf-8")
            for profile,path in (("v11-absolute",old),("absolute",new)):
                self.assertEqual(ghx.pack(src,path,profile),len(notes))
                self.assertEqual(ghx.verify(path,src),len(notes))
                self.assertEqual(validator.validate(path)["actual_notes"],len(notes))
            self.assertLessEqual(new.stat().st_size,old.stat().st_size)
            with ghx.Reader(old) as r:
                for offset in r.offsets:
                    r.file.seek(offset+4)
                    self.assertLessEqual(r.file.read(1)[0],15)

    def test_codec_selection(self):
        tokens=[str(i*125).encode() for i in range(500)]
        raw=make_rows(tokens)
        payload=binary.encode(raw,columns.transform(raw),
                              lambda d:min([(0,d),(1,zlib.compress(d))],key=lambda x:len(x[1])))
        self.assertEqual(ghx.decompress(16,payload,len(raw)),raw)
        self.assertEqual(validator.decode(16,payload,len(raw)),raw)


if __name__=="__main__":
    unittest.main()
