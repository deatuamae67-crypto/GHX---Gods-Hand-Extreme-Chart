import io
import unittest
from zipfile import ZipFile

from ghx_split_bundle_trial import Note, open_bundle, write_bundle


class BundleTests(unittest.TestCase):
    def setUp(self):
        self.meta = {"sections.json": b"[{}, {}, {}]\n", "types.json": b'["tap"]',
                     "song.json": '{"name":"ação"}'.encode()}
        a = Note(3, 0, 0, 2, 1)
        self.notes = [a, a, Note(1, 2, 3, 0, 0)]
        self.stream = io.BytesIO()

    def write(self):
        write_bundle(self.stream, self.meta, iter(self.notes), max_notes=3, block_notes=2)

    def test_roundtrip(self):
        self.write()
        first = self.stream.getvalue()
        self.write()
        self.assertEqual(self.stream.getvalue(), first)
        with open_bundle(self.stream, max_bytes=4096, max_notes=3) as b:
            self.assertEqual(b.metadata, self.meta)
            self.assertEqual(b[1], self.notes[1])
            self.assertEqual(list(b.scan()), self.notes)
            self.assertEqual(b.verify(self.meta, self.notes)[0], 3)
            with self.assertRaises(ValueError):
                b.verify(self.meta, reversed(self.notes))
            with self.assertRaises(ValueError):
                b.verify(dict(self.meta, **{"sections.json": b"[{},{},{}]"}), self.notes)

    def test_limits(self):
        self.write()
        for limit, count in [(1,3), (4096,2)]:
            with self.assertRaises(ValueError), open_bundle(self.stream, max_notes=count, max_bytes=limit):
                pass
        for field in ({"section": 3}, {"type_id": 2}):
            self.notes[0] = self.notes[1]._replace(**field)
            with self.assertRaises(ValueError):
                self.write()

    def test_mismatched_directory(self):
        self.write()
        changed = io.BytesIO()
        with ZipFile(self.stream) as src, ZipFile(changed, "w") as dst:
            for name in src.namelist():
                dst.writestr(name, b"[]" if name == "types.json" else src.read(name))
        with open_bundle(changed, max_notes=3, max_bytes=4096) as b:
            with self.assertRaises(ValueError):
                b[0]
            with self.assertRaises(ValueError):
                list(b.scan())
