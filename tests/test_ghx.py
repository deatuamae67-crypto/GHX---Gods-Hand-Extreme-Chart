import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import ghx
import validate_ghx


class GHXTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.src = self.root / "source.json"
        self.dst = self.root / "chart.ghx"
        self.out = self.root / "output.json"

    def source(self, text):
        self.src.write_text(text, encoding="utf-8")

    def test_roundtrip_all_profiles_and_duplicate_notes(self):
        text = '{"song":{"notes":[{"sectionNotes":[[1.1234567890123456789,0,0,"Custom"],[1.1234567890123456789,0,0,"Custom"],[2,1,1.25,{"extra":true}]],"bpm":120},{"sectionNotes":[]},{"mustHitSection":false},{"sectionNotes":[[3,7,0]]}],"events":[[1,["hey"]]],"song":"Unicode \u2603"},"extra":null}'
        self.source(text)
        for profile in ("fast", "balanced", "max"):
            with self.subTest(profile=profile):
                self.assertEqual(ghx.pack(self.src, self.dst, profile, block_size=45), 4)
                self.assertEqual(ghx.verify(self.dst, self.src), 4)
                self.assertEqual(validate_ghx.validate(self.dst)["actual_notes"], 4)
                with ghx.Reader(self.dst) as r:
                    notes = list(r.records())
                    self.assertGreater(len(r.offsets), 1)
                    self.assertEqual(notes[0], notes[1])
                    self.assertEqual(notes[3][0], 3)
                self.assertEqual(ghx.unpack(self.dst, self.out), 4)
                self.assertEqual(ghx.DECODER.decode(text),
                                 ghx.DECODER.decode(self.out.read_text(encoding="utf-8")))

    def test_small_predictive_columns(self):
        tokens = [b"[%d,%d,0]" % (i * 43, i % 4) for i in range(512)]
        raw = b"".join(ghx.RECORD.pack(0, len(t)) + t for t in tokens)
        columns = ghx.ghx_columns.transform(raw)
        streams = list(ghx.ghx_lzma.short_columns(columns))
        self.assertEqual(len(streams), 2)
        self.assertFalse(list(ghx.ghx_lzma.short_columns(bytes((256 << 10) + 1))))
        for stream in streams:
            packet = b"\1" + len(columns).to_bytes(4, "little") + stream
            self.assertEqual(ghx.decompress(21, packet, len(raw)), raw)
            with self.assertRaises(ValueError):
                ghx.decompress(21, packet[:-1], len(raw))
        codec, payload = ghx.compress(raw, "max")
        self.assertLessEqual(len(payload), 5 + min(map(len, streams)))
        self.assertEqual(ghx.decompress(codec, payload, len(raw)), raw)

    def test_max_compares_the_complete_lzma_packet(self):
        # A short stream can beat DEFLATE by fewer than five bytes.
        # Look for that boundary with the platform's installed codecs.
        raw = b""
        for i in range(16):
            token = b"[%d,%d,0]" % (43 * i, i % 4)
            raw += ghx.RECORD.pack(0, len(token)) + token
            with patch.object(ghx.ghx_lzma, "short_columns", return_value=()):
                previous = ghx.compress(raw, "max")
            columns = ghx.ghx_columns.transform(raw)
            size = min(map(len, ghx.ghx_lzma.short_columns(columns)))
            if size < len(previous[1]) < size + 5:
                self.assertEqual(ghx.compress(raw, "max"), previous)
                return
        self.fail("no fixture exercised a change of winner after framing")

    def test_v38_keeps_its_historical_candidate_set(self):
        token = b"[21,2,0]"
        raw = ghx.RECORD.pack(0, len(token)) + token
        with patch.object(ghx.ghx_lzma, "short_columns", side_effect=AssertionError):
            codec, payload = ghx.compress(raw, "v38-absolute")
        self.assertEqual(ghx.decompress(codec, payload, len(raw)), raw)

    def test_empty_chart(self):
        self.source('{"song":{"notes":[{"sectionNotes":[]}]}}')
        self.assertEqual(ghx.pack(self.src, self.dst), 0)
        self.assertEqual(ghx.verify(self.dst, self.src), 0)
        self.assertEqual(ghx.unpack(self.dst, self.out), 0)

    def test_stream_boundary(self):
        # A long run of ordinary, explicit notes crosses several input reads.
        chart = {"song": {"notes": [{"sectionNotes": [[i, i % 8, 0] for i in range(12000)]}]}}
        self.source(json.dumps(chart))
        self.assertEqual(ghx.pack(self.src, self.dst, block_size=32768), 12000)
        self.assertEqual(ghx.verify(self.dst, self.src), 12000)

    def test_all_codec_streams(self):
        raw = bytes(range(256)) * 12
        for codec, packed in [(0, raw), (1, ghx.zlib.compress(raw)),
                              (2, ghx.bz2.compress(raw)), (3, ghx.lzma.compress(raw))]:
            self.assertEqual(ghx.decompress(codec, packed, len(raw)), raw)
            with self.assertRaises((ValueError, OSError, ghx.zlib.error, ghx.lzma.LZMAError)):
                ghx.decompress(codec, packed, len(raw) - 1)
            with self.assertRaises((ValueError, OSError, ghx.zlib.error, ghx.lzma.LZMAError)):
                ghx.decompress(codec, packed + b"x", len(raw))

    def test_corruption_and_truncation(self):
        self.source('{"song":{"notes":[{"sectionNotes":[[1,2,0],[2,3,0]]}]}}')
        ghx.pack(self.src, self.dst)
        original = self.dst.read_bytes()
        for data in (original[:-1], original[:-1] + bytes([original[-1] ^ 1]),
                     original[:ghx.HEADER.size + ghx.BLOCK.size] +
                     bytes([original[ghx.HEADER.size + ghx.BLOCK.size] ^ 1]) +
                     original[ghx.HEADER.size + ghx.BLOCK.size + 1:]):
            self.dst.write_bytes(data)
            with self.assertRaises((ValueError, OSError, ghx.zlib.error, ghx.lzma.LZMAError)):
                ghx.verify(self.dst)

    def test_declared_count_not_authoritative(self):
        self.source('{"song":{"notes":[{"sectionNotes":[[1,2,0],[2,3,0]]}]}}')
        ghx.pack(self.src, self.dst)
        data = self.dst.read_bytes()
        _, offset, _, _ = ghx.FOOTER.unpack(data[-ghx.FOOTER.size:])
        with ghx.Reader(self.dst) as reader:
            manifest = reader.manifest
        manifest["notes"] = 3
        encoded = ghx.encode_json(manifest).encode()
        self.dst.write_bytes(data[:offset] + encoded +
                             ghx.FOOTER.pack(b"GHXE", offset, len(encoded), ghx.digest(encoded)))
        with self.assertRaises(ghx.GHXError):
            ghx.verify(self.dst)
        with self.assertRaises(ValueError):
            validate_ghx.validate(self.dst)

    def test_limit_and_source_mismatch(self):
        self.source('{"song":{"notes":[{"sectionNotes":[[1,2,0],[2,3,0]]}]}}')
        ghx.pack(self.src, self.dst)
        with self.assertRaises(ghx.GHXError):
            ghx.verify(self.dst, limit=1)
        self.source('{"song":{"notes":[{"sectionNotes":[[1,2,0],[2,4,0]]}]}}')
        with self.assertRaises(ghx.GHXError):
            ghx.verify(self.dst, self.src)

    def test_invalid_input_and_atomic_output(self):
        self.dst.write_bytes(b"existing")
        for text in ('{"song":{"notes":[{"sectionNotes":[[1,2]]}]}}',
                     '{"song":{"notes":[]},"song":{"notes":[]}}',
                     '{"song":{"notes":[{"sectionNotes":[[NaN,2,0]]}]}}',
                     '{"song":{"notes":[]}} trailing'):
            self.source(text)
            with self.assertRaises(ghx.GHXError):
                ghx.pack(self.src, self.dst)
            self.assertEqual(self.dst.read_bytes(), b"existing")


if __name__ == "__main__":
    unittest.main()
