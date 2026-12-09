import json
from pathlib import Path
import random
import struct
import tempfile
import unittest

import ghx
import ghx_columns
import validate_ghx


def raw_records(rows):
    result = bytearray()
    for section, note in rows:
        result.extend(struct.pack("<II", section, len(note)))
        result.extend(note)
    return bytes(result)


class ColumnTests(unittest.TestCase):
    def test_exact_lexemes_and_duplicates(self):
        rows = [
            (0, b'[0,0,0]'), (0, b'[0,0,0]'),
            (0, b'[123.000,-1,0.001,"x,y",{"a":[2,3]}]'),
            (1, b'[-0.000,2,1E-20]'),
            (1, b'[1.234567890123456789,3,100000000000000000000000]'),
            (1, b'[-999999999999999999,4,0]'),
            (1, b'[999999999999999999,4,0]'),
            (1, b'[-999999999999999999,4,0]'),
            (7, b'[1.000,7,0]'),
        ]
        raw = raw_records(rows)
        filtered = ghx_columns.transform(raw)
        self.assertEqual(ghx_columns.restore(filtered, len(raw)), raw)
        self.assertEqual(validate_ghx.inverse_columns(filtered, len(raw)), raw)
        for codec, fn in [(4, ghx.zlib.compress), (5, ghx.bz2.compress), (6, ghx.lzma.compress)]:
            payload = struct.pack("<I", len(filtered)) + fn(filtered)
            self.assertEqual(ghx.decompress(codec, payload, len(raw)), raw)
            self.assertEqual(validate_ghx.decode(codec, payload, len(raw)), raw)

    def test_seeded_random_roundtrip(self):
        rng = random.Random(2026)
        rows = []
        section = 0
        for i in range(3000):
            if rng.randrange(15) == 0:
                section += 1
            timestamp = f'{rng.randint(-10000, 100000)}.{rng.randrange(100000):05d}'
            note = ('[' + timestamp + ',' + str(rng.randrange(2048)) +
                    ',' + str(rng.randrange(100)) + ',"custom, \\"quoted\\""]')
            rows.append((section, note.encode()))
        raw = raw_records(rows)
        data = ghx_columns.transform(raw)
        self.assertEqual(ghx_columns.restore(data, len(raw)), raw)
        self.assertEqual(validate_ghx.inverse_columns(data, len(raw)), raw)

    def test_reject_bad_column_data(self):
        raw = raw_records([(0, b'[1,0,0]'), (0, b'[2,1,0]')])
        data = ghx_columns.transform(raw)
        for invalid in (data[:-1], data + b'\0', struct.pack("<I", 3)+data[4:],
                        struct.pack("<I", 0xffffffff)+data[4:]):
            for inverse in (ghx_columns.restore, validate_ghx.inverse_columns):
                with self.assertRaises(ValueError):
                    inverse(invalid, len(raw))
        for inverse in (ghx_columns.restore, validate_ghx.inverse_columns):
            with self.assertRaises(ValueError):
                inverse(data, len(raw)-1)
            with self.assertRaises(ValueError):
                inverse(data, len(raw)+1)

    def test_profile_improvement_and_legacy_compatibility(self):
        chart = {"song": {"notes": [{"sectionNotes": [[i*125, i % 8, 0]
                                                    for i in range(20000)]}]}}
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp)/"source.json"
            src.write_text(json.dumps(chart), encoding="utf-8")
            sizes = {}
            for profile in ("legacy-max", "max", "v02-absolute"):
                dest = Path(tmp)/(profile+".ghx")
                self.assertEqual(ghx.pack(src, dest, profile), 20000)
                self.assertEqual(ghx.verify(dest, src), 20000)
                self.assertEqual(validate_ghx.validate(dest)["actual_notes"], 20000)
                sizes[profile] = dest.stat().st_size
                with ghx.Reader(dest) as reader:
                    reader.file.seek(reader.offsets[0]+4)
                    codec = reader.file.read(1)[0]
                    if profile == "legacy-max":
                        self.assertLessEqual(codec, 3)
                    else:
                        self.assertIn(codec, (4, 5, 6))
            self.assertLess(sizes["max"], sizes["legacy-max"])
            self.assertLessEqual(sizes["v02-absolute"], sizes["max"])


if __name__ == "__main__":
    unittest.main()
