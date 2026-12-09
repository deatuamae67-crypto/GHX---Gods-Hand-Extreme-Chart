import json
from pathlib import Path
import random
import struct
import tempfile
import unittest

import ghx
import ghx_columns as col
import ghx_mixed as mixed
import validate_ghx as validator


class MixedTests(unittest.TestCase):
    def test_context_roundtrip(self):
        rng = random.Random(2026)
        for raw in (b"x", b"\x10\x21\x32"*3000, bytes(range(256))*40,
                    bytes(rng.randrange(256) for _ in range(5000))):
            encoded = mixed.context_encode(raw)
            self.assertEqual(mixed.context_decode(encoded, len(raw)), raw)
            self.assertEqual(validator.inverse_context(encoded, len(raw)), raw)
            for bad in (encoded[:-1], encoded+b"x", b"\xff"+encoded[1:]):
                for decode in (mixed.context_decode, validator.inverse_context):
                    with self.assertRaises(ValueError):
                        decode(bad, len(raw))

    def test_dictionary_exact(self):
        fields = [b"", b',["hello, world",{"a":2}]', b',"Custom"', b',"Custom"']*100
        raw = bytearray()
        for field in fields:
            col.put_blob(raw, field)
        encoded = mixed.dictionary_encode(raw, len(fields))
        self.assertIsNotNone(encoded)
        self.assertLess(len(encoded), len(raw))
        self.assertEqual(mixed.dictionary_decode(encoded, len(fields), len(raw)), raw)
        self.assertEqual(validator.inverse_dictionary(encoded, len(fields), len(raw)), raw)
        for bad in (encoded[:-1], encoded+b"x", b"\0"+encoded[1:]):
            for decode in (mixed.dictionary_decode, validator.inverse_dictionary):
                with self.assertRaises(ValueError):
                    decode(bad, len(fields), len(raw))
        for decode in (mixed.dictionary_decode, validator.inverse_dictionary):
            with self.assertRaises(ValueError):
                decode(encoded, len(fields), len(raw)-1)

    def test_mixed_and_independent_decoders(self):
        raw = bytearray()
        for i in range(3000):
            note = f'[{i*125},{i%8},0,"Custom",{{"a":[1,2]}}]'.encode()
            raw.extend(struct.pack("<II", i//100, len(note))+note)
        raw = bytes(raw)
        filtered = col.transform(raw)
        # Force storage of each column to exercise the dictionary path.
        packed = mixed.encode(filtered, lambda d: (0, d))
        self.assertTrue(packed[4+4*13] & 128)
        self.assertEqual(ghx.decompress(11, packed, len(raw)), raw)
        self.assertEqual(validator.decode(11, packed, len(raw)), raw)
        # Exercise genuinely different subcodecs in a single container.
        counter = iter((0, 1, 2, 9, 12, 3))
        def choose(data):
            codec = next(counter)
            funcs = {0: bytes, 1: ghx.zlib.compress, 2: ghx.bz2.compress,
                     3: ghx.lzma.compress, 9: ghx.ghx_rans.encode, 12: mixed.context_encode}
            candidate = funcs[codec](data)
            return (codec, candidate) if len(candidate) <= len(data) else (0, data)
        packed = mixed.encode(filtered, choose)
        self.assertEqual(ghx.decompress(11, packed, len(raw)), raw)
        self.assertEqual(validator.decode(11, packed, len(raw)), raw)
        for bad in (packed[:-1], packed+b"x", packed[:4]+b"\x0b"+packed[5:],
                    b"\xff"*4+packed[4:]):
            for decode in (ghx.decompress, validator.decode):
                with self.assertRaises(ValueError):
                    decode(11, bad, len(raw))

    def test_frozen_profile_and_new_profile(self):
        rng = random.Random(81)
        chart = {"song":{"notes":[{"sectionNotes":[
            [i*3, rng.randrange(8), rng.choice([0,125,250]),
             rng.choice(["Custom alpha", "Custom beta", "Normal"])]
            for i in range(4000)]}]}}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src, old, new = root/"source.json", root/"old.ghx", root/"new.ghx"
            src.write_text(json.dumps(chart), encoding="utf-8")
            self.assertEqual(ghx.pack(src, old, "v03-absolute"), 4000)
            self.assertEqual(ghx.pack(src, new, "absolute"), 4000)
            self.assertLessEqual(new.stat().st_size, old.stat().st_size)
            for path in (old, new):
                self.assertEqual(ghx.verify(path, src), 4000)
                self.assertEqual(validator.validate(path)["actual_notes"], 4000)
            with ghx.Reader(old) as reader:
                for offset in reader.offsets:
                    reader.file.seek(offset+4)
                    self.assertLessEqual(reader.file.read(1)[0], 10)


if __name__ == "__main__":
    unittest.main()
