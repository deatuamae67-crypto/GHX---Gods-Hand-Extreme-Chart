import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile, ZIP_DEFLATED
import zlib

from interop.read_maximum import arrays, inspect, load


class ReferenceTests(unittest.TestCase):
    def test_markers(self):
        self.assertEqual(arrays(b'[{},{"sectionNotes":[{"__gh_stream":0}]}]'), 1)
        for marker in (b'1', b'false', b'null'):
            with self.assertRaises(ValueError):
                arrays(b'[{"sectionNotes":[{"__gh_stream":'+marker+b'}]}]')

    def test_zip(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/"chart.ghx"
            with ZipFile(path, "w", ZIP_DEFLATED) as z:
                z.writestr("notes.bin", b"sample")
            self.assertEqual(load(path), b"sample")

    def test_mismatch_and_crc(self):
        raw = b"GHXB\x04" + bytes([241,126,55,174,0])
        with patch("interop.read_maximum.subprocess.check_output",
                   side_effect=[b"[]", b"12344 17 2 0 0 1000"]) as run:
            with self.assertRaises(ValueError):
                inspect(raw + bytes(4), "unused")
            run.assert_not_called()
            with self.assertRaisesRegex(ValueError, "disagree"):
                inspect(raw + zlib.crc32(raw).to_bytes(4,"little"), "unused")

    def test_native_limits(self):
        raw = b"GHXB\x04" + bytes([241,126,55,174,0])
        data = raw + zlib.crc32(raw).to_bytes(4, "little")
        with patch("interop.read_maximum.subprocess.check_output") as run:
            for opts in (dict(max_notes=12344), dict(max_notes=1<<64), dict(timeout=0)):
                with self.assertRaises(ValueError):
                    inspect(data, "unused", **opts)
            run.assert_not_called()
            run.side_effect = [b"[]", b"12345 17 2 18 0 1000"]
            with self.assertRaisesRegex(ValueError, "summary"):
                inspect(data, "unused")
