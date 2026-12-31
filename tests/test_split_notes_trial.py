import io
import unittest
import zipfile

from ghx_split_container_trial import write_container
from ghx_split_notes_trial import MARKER, Note, Notes, archive_notes, write_notes


class NoteTests(unittest.TestCase):
    def setUp(self):
        n = Note(2**64-1, 3, 0, 7, 9)
        self.rows = [n, n, Note(0, 1, 2**63, 2, 1)]
        self.stream = io.BytesIO()
        write_notes(self.stream, iter(self.rows), block_notes=2, max_notes=3)

    def test_exact(self):
        reader = Notes(self.stream, max_notes=3)
        self.assertEqual(reader.verify(self.rows)[0], 3)
        self.assertEqual([reader[i] for i in (2,1,0)], self.rows[::-1])
        with self.assertRaises(ValueError):
            reader.verify(reversed(self.rows))
        with self.assertRaises(IndexError):
            reader[-1]

    def test_limits(self):
        with self.assertRaises(ValueError):
            Notes(self.stream, max_notes=2)
        for words in ([MARKER, 2], [0], []):
            write_container(self.stream, words)
            with self.assertRaises(ValueError):
                Notes(self.stream, max_notes=3)
        write_notes(self.stream, [], max_notes=0)
        self.assertEqual(Notes(self.stream, max_notes=0).verify([])[0], 0)
        with self.assertRaises(ValueError):
            write_notes(self.stream, [Note(-1,0,0,0,0)], max_notes=1)

    def test_zip(self):
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as archive:
            archive.writestr("notes", self.stream.getvalue())
        with archive_notes(data, "notes", max_notes=3, max_bytes=4096) as reader:
            self.assertEqual(reader[1], self.rows[1])
            self.assertEqual(list(reader.scan()), self.rows)

    def test_one_fetch_per_block_without_cache_space(self):
        from unittest.mock import patch
        reader = Notes(self.stream, max_notes=3, cache_words=1)
        with patch.object(reader._words, "_load", wraps=reader._words._load) as load:
            self.assertEqual(reader[0], self.rows[0])
            self.assertEqual(load.call_count, 1)
            load.reset_mock()
            self.assertEqual(reader[1], self.rows[1])
            self.assertEqual(load.call_count, 2)
        for start, width in [(-1, 1), (0, 0), (0, 65), (15, 2)]:
            with self.assertRaises(IndexError):
                reader._words.read_record(start, width)
