import json
from pathlib import Path
import random
import struct
import tempfile
import unittest

import ghx
import ghx_columns
import ghx_rans
import validate_ghx


class AdvancedTests(unittest.TestCase):
    def test_rans_exact(self):
        rng = random.Random(919)
        for raw in (b"a", b"a"*2048, bytes(range(256))*8,
                    bytes(rng.randrange(256) for _ in range(12000)),
                    b"abcabcab"*900):
            encoded = ghx_rans.encode(raw)
            self.assertEqual(ghx_rans.decode(encoded, len(raw)), raw)
            self.assertEqual(validate_ghx.inverse_rans(encoded, len(raw)), raw)
            for invalid in (encoded[:-1], encoded+b"\0", b"\0\0"+encoded[2:]):
                for decoder in (ghx_rans.decode, validate_ghx.inverse_rans):
                    with self.assertRaises(ValueError):
                        decoder(invalid, len(raw))

    def test_filtered_new_codecs(self):
        payload = b"[123.125,7,0,\"Extra\"]"
        raw = (struct.pack("<II", 0, len(payload))+payload)*500
        filtered = ghx_columns.transform(raw)
        for codec, encoded, size, expected in (
                (9, ghx_rans.encode(raw), len(raw), raw),
                (10, struct.pack("<I", len(filtered))+ghx_rans.encode(filtered),
                 len(raw), raw)):
            self.assertEqual(ghx.decompress(codec, encoded, size), expected)
            self.assertEqual(validate_ghx.decode(codec, encoded, size), expected)

    @unittest.skipIf(ghx.zstd is None, "optional Zstandard not installed")
    def test_zstd_integrity(self):
        raw = bytes(range(256))*16
        frame = ghx.zstd.ZstdCompressor(write_checksum=True).compress(raw)
        for decoder in (ghx.decompress, validate_ghx.decode):
            self.assertEqual(decoder(7, frame, len(raw)), raw)
            for invalid, size in ((frame+b"x", len(raw)), (frame+frame, len(raw)),
                                  (frame[:-1], len(raw)), (frame, len(raw)-1)):
                with self.assertRaises(ValueError):
                    decoder(7, invalid, size)
        payload = b"[1,0,0]"
        raw = (struct.pack("<II", 0, len(payload))+payload)*50
        filtered = ghx_columns.transform(raw)
        packed = struct.pack("<I", len(filtered))+ghx.zstd.ZstdCompressor().compress(filtered)
        self.assertEqual(ghx.decompress(8, packed, len(raw)), raw)
        self.assertEqual(validate_ghx.decode(8, packed, len(raw)), raw)

    def test_absolute_and_block_search(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root/"test.json"
            src.write_text(json.dumps({"song":{"notes":[{"sectionNotes":
                [[i*25, i%4, 0] for i in range(1500)]+[[99999,0,0]]*3}]}}), encoding="utf-8")
            old = root/"old.ghx"
            new = root/"new.ghx"
            winner = root/"best.ghx"
            ghx.pack(src, old, "v02-absolute", 16384)
            ghx.pack(src, new, "absolute", 16384)
            self.assertLessEqual(new.stat().st_size, old.stat().st_size)
            sizes = [4096, 16384, 65536]
            expected = []
            for block_size in sizes:
                p = root/"candidate.ghx"
                ghx.pack(src, p, "absolute", block_size)
                expected.append((p.stat().st_size, block_size))
            count, selected = ghx.optimize(src, winner, "absolute", sizes)
            self.assertEqual(count, 1503)
            self.assertEqual((winner.stat().st_size, selected), min(expected))
            self.assertEqual(ghx.verify(winner, src), count)
            self.assertEqual(validate_ghx.validate(winner)["actual_notes"], count)


if __name__ == "__main__":
    unittest.main()
