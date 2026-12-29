import io
import os
import struct
import subprocess
import unittest
import zlib
from unittest.mock import patch

from ghx_split_algebra import bitplanes, lifting
from ghx_split_native_trial import export_native
from ghx_split_notes_trial import Note, Notes, write_notes
from ghx_split_temporal import transform
from ghx_split_transform_trial import xor_words


class NativeTests(unittest.TestCase):
    def setUp(self):
        a = Note(2**64-1, 7, 2**63, 2, 0)
        self.rows = [a, a, Note(0, 3, 0, 0, 1), Note(17, 1, 9, 1, 2)]

    def export(self, rows):
        src, dst = io.BytesIO(), io.BytesIO()
        write_notes(src, rows, max_notes=4, block_notes=2)
        self.assertEqual(export_native(src, dst, max_notes=4), len(rows))
        self.assertEqual(src.getvalue(), dst.getvalue())
        self.assertEqual(list(Notes(dst, max_notes=4).scan()), rows)
        return dst.getvalue()

    def check_native(self, data, rows):
        exe = os.getenv("GHX_GXT_DUMP")
        if exe:
            result = subprocess.run([exe], input=data, capture_output=True, timeout=10)
            if rows is None:
                self.assertEqual(result.returncode, 1)
            else:
                self.assertEqual(result.returncode, 0)
                self.assertEqual([Note(*map(int, s.split())) for s in
                                  result.stdout.splitlines()], rows)

    def test_roundtrip(self):
        self.check_native(self.export([]), [])
        data = self.export(self.rows)
        self.check_native(data, self.rows)
        for pos in (0, 4, 8, 16, 24, 35, len(data)-1):
            changed = bytearray(data)
            changed[pos] ^= 128
            self.check_native(changed, None)
        self.check_native(data[:-1], None)

    def test_every_transform(self):
        for mode in range(6):
            def force(words):
                residuals = (transform(words, mode) if mode < 3 else
                             (xor_words, bitplanes, lifting)[mode-3](words))
                return (struct.pack("<BBI", 0, mode, len(words)) +
                        zlib.compress(b"".join(struct.pack("<Q", w) for w in residuals)))
            with patch("ghx_split_writer_trial.encode", force):
                self.check_native(self.export(self.rows), self.rows)

    def test_late_corruption(self):
        src = io.BytesIO(self.export(self.rows))
        src.seek(-1, 2)
        old = src.read(1)
        src.seek(-1, 2)
        src.write(bytes([old[0]^1]))
        with self.assertRaises(ValueError):
            export_native(src, io.BytesIO(), max_notes=4)

    @unittest.skipUnless(os.getenv("GHX_GXT_DUMP"), "native executable required")
    def test_direct_adaptive_matrix(self):
        import ghx_split_entropy_trial as entropy
        from ghx_split_index_selector import pack_offsets, compact, elias
        import random
        rng = random.Random(251)
        rows = self.rows + [Note(*(rng.getrandbits(64) for _ in range(5))) for _ in range(31)]
        codecs = [zlib.compress, entropy.ghx_rans.encode, entropy.ghx_arithmetic.encode,
                  entropy.ghx_split_rans_interleaved.encode,
                  entropy.ghx_split_rans_context_trial.encode,
                  entropy.ghx_split_rans_order1_trial.encode,
                  entropy.ghx_split_rans_hybrid_trial.encode,
                  entropy.ghx_split_adaptive_codec.encode]
        for tag, codec in enumerate(codecs):
            def force(words):
                raw = struct.pack("<%dQ" % len(words), *words)
                return struct.pack("<BBI", tag, 0, len(words)) + codec(raw)
            for index, encode in enumerate((pack_offsets, compact, elias)):
                def directory(lengths):
                    return bytes([index]) + encode(lengths)
                with self.subTest(tag=tag, index=index), \
                     patch("ghx_split_writer_trial.encode", force), \
                     patch("ghx_split_container_trial.encode_directory", directory):
                    src = io.BytesIO()
                    write_notes(src, rows, max_notes=len(rows), block_notes=9)
                    self.check_native(src.getvalue(), rows)
                    self.assertEqual(list(Notes(src, max_notes=len(rows)).scan()), rows)

    @unittest.skipUnless(os.getenv("GHX_GXT_DUMP"), "native executable required")
    def test_bad_streams_with_valid_digest(self):
        from ghx_split_integrity_trial import block_digest
        from ghx_split_container_trial import HEADER, MAGIC
        from ghx_split_index_selector import encode_directory
        for tag in range(8):
            block = struct.pack("<BBI", tag, 0, 1) + bytes(33)
            directory = encode_directory([len(block)])
            header = HEADER.pack(MAGIC, 5, 1, len(block), len(directory))
            self.check_native(header + block + directory + block_digest(0, block), None)
