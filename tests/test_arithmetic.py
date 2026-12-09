import json
from pathlib import Path
import random
import struct
import tempfile
import unittest

import ghx
import ghx_arithmetic as arithmetic
import ghx_columns as columns
import ghx_mixed as mixed
import validate_ghx as validator


class ArithmeticTests(unittest.TestCase):
    def test_roundtrip_independent(self):
        rng = random.Random(7731)
        fixtures = [b"\x00", b"\xff", b"\x7f", bytes(range(256)),
                    b"\x00"*500, b"abcd"*1024,
                    bytes(rng.randrange(256) for _ in range(4096)),
                    b"abcaxabcbyabccz"*200]
        for data in fixtures:
            with self.subTest(length=len(data)):
                encoded = arithmetic.encode(data)
                self.assertEqual(arithmetic.decode(encoded, len(data)), data)
                self.assertEqual(validator.inverse_arithmetic(encoded, len(data)), data)
                for bad in (encoded[:-1], encoded+b"\0", b"\xff"+encoded[1:]):
                    for decode in (arithmetic.decode, validator.inverse_arithmetic):
                        with self.assertRaises(ValueError):
                            decode(bad, len(data))

    def test_context_order_and_adaptation(self):
        m = arithmetic.Model()
        p, keys = m.predict(1)
        self.assertEqual(p, 2048)
        m.history = 0x010000
        _, other = m.predict(1)
        self.assertEqual(keys[:3], other[:3])
        self.assertNotEqual(keys[3], other[3])
        for _ in range(100):
            m.update(other, 0)
        self.assertGreater(m.predict(1)[0], 3500)

    def test_compact_mixed_and_independent_inverse(self):
        raw = bytearray()
        for i in range(500):
            note = f'[{i*125},{i%8},0,"Custom"]'.encode()
            raw.extend(struct.pack("<II", i//100, len(note))+note)
        raw = bytes(raw)
        transformed = columns.transform(raw)
        def choose(data):
            packed = arithmetic.encode(data)
            return (13, packed) if len(packed) < len(data) else (0, data)
        fixed = mixed.encode(transformed, choose)
        compact = mixed.compact(fixed)
        self.assertLess(len(compact), len(fixed))
        self.assertEqual(ghx.decompress(15, compact, len(raw)), raw)
        self.assertEqual(validator.decode(15, compact, len(raw)), raw)
        filtered = struct.pack("<I", len(transformed))+arithmetic.encode(transformed)
        self.assertEqual(ghx.decompress(14, filtered, len(raw)), raw)
        self.assertEqual(validator.decode(14, filtered, len(raw)), raw)
        for bad in (compact[:-1], compact+b"x", b"\x80\x00"+compact):
            for decode in (ghx.decompress, validator.decode):
                with self.assertRaises(ValueError):
                    decode(15, bad, len(raw))

    def test_v04_profile_and_absolute(self):
        rng = random.Random(551)
        notes = [[i*4, rng.randrange(8), rng.choice([0,125,250]),
                  rng.choice(["Normal","Alt","Custom"])] for i in range(1200)]
        notes += [[5000,3,0],[5000,3,0]]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, old, new = root/"source.json", root/"old.ghx", root/"new.ghx"
            source.write_text(json.dumps({"song":{"notes":[{"sectionNotes":notes}]}}),
                              encoding="utf-8")
            self.assertEqual(ghx.pack(source, old, "v04-absolute"), len(notes))
            self.assertEqual(ghx.pack(source, new, "absolute"), len(notes))
            self.assertLessEqual(new.stat().st_size, old.stat().st_size)
            for path in (old, new):
                self.assertEqual(ghx.verify(path, source), len(notes))
                self.assertEqual(validator.validate(path)["actual_notes"], len(notes))
            with ghx.Reader(old) as reader:
                for offset in reader.offsets:
                    reader.file.seek(offset+4)
                    self.assertLessEqual(reader.file.read(1)[0], 12)


if __name__ == "__main__":
    unittest.main()
