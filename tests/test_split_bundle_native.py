import io
import os
import subprocess
import unittest
from zipfile import ZipFile, ZIP_DEFLATED

from ghx_split_bundle_trial import Note, NOTES, write_bundle


@unittest.skipUnless(os.getenv("GHX_BUNDLE_CHECK"), "requires external engine JSON parser")
class BundleNative(unittest.TestCase):
    def setUp(self):
        a = Note(2**64-1, 7, 0, 2, 1)
        self.rows = [a, a, Note(1, 0, 2**63, 0, 0)]
        self.meta = {"sections.json": b"[{}, {}, {}]", "types.json": b'["tap"]',
                     "song.json": '{"title":"ação"}'.encode(), "events.json": b"[]",
                     "chart.json": b"{}", "stage.json": b"{}"}

    def encode(self, rows):
        output = io.BytesIO()
        write_bundle(output, self.meta, rows, max_notes=3, block_notes=2)
        return output.getvalue()

    def check(self, data, expected=None):
        p = subprocess.run([os.environ["GHX_BUNDLE_CHECK"]], input=data,
                           capture_output=True, timeout=10)
        self.assertEqual(p.returncode, 1 if expected is None else 0, p.stderr)
        if expected is None:
            self.assertFalse(p.stdout)
        else:
            self.assertEqual([Note(*map(int, row.split())) for row in p.stdout.splitlines()],
                             expected[::-1])

    def test_roundtrip(self):
        for rows in ([], self.rows):
            self.check(self.encode(rows), rows)

    def test_headers(self):
        raw = self.encode(self.rows)
        for pos in (0, 14, 30, len(raw)-6, len(raw)-1):
            damaged = bytearray(raw)
            damaged[pos] ^= 1
            self.check(damaged)
        self.check(raw[:-1])

    def test_repacked(self):
        with ZipFile(io.BytesIO(self.encode(self.rows))) as source:
            note_bytes = source.read(NOTES)
        for name, value in [("sections.json", b"[{}]"), ("types.json", b"[]"),
                            ("song.json", b"{"), ("other.json", b"{}"), (NOTES, note_bytes)]:
            output = io.BytesIO()
            with ZipFile(output, "w") as archive:
                for k, v in self.meta.items():
                    archive.writestr(k, value if k == name else v)
                if name == "other.json":
                    archive.writestr(name, value)
                archive.writestr(NOTES, note_bytes, ZIP_DEFLATED if name == NOTES else 0)
            self.check(output.getvalue())
