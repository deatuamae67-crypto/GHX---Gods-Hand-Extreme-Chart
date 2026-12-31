import tempfile
import unittest
from pathlib import Path
from ghx_split_publish_trial import publish
from ghx_split_container_trial import open_container

class PublishTests(unittest.TestCase):
    def test_roundtrip(self):
        words = [0, 7, 7, (1<<64)-1, 0]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"chart.gxt"
            self.assertEqual(publish(path, lambda: iter(words), max_records=5, block_words=2)[0], 5)
            with path.open("rb") as stream:
                reader = open_container(stream)
                self.assertEqual(list(reader.iter_words()), words)
                self.assertEqual(reader[3], words[3])

    def test_failure_preserves_destination(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"chart.gxt"
            path.write_bytes(b"original")
            sources = iter(([1, 2], [2, 1]))
            with self.assertRaises(ValueError):
                publish(path, lambda: iter(next(sources)), max_records=2)
            self.assertEqual(path.read_bytes(), b"original")
            with self.assertRaises(ValueError):
                publish(path, lambda: iter([1, 2]), max_records=1)
            self.assertEqual(path.read_bytes(), b"original")
            self.assertEqual(list(Path(folder).iterdir()), [path])

    def test_parallel_publication(self):
        words = [0, 7, 7, (1<<64)-1, 0]
        with tempfile.TemporaryDirectory() as folder:
            serial = Path(folder)/"serial.gxt"
            parallel = Path(folder)/"parallel.gxt"
            a = publish(serial, lambda: iter(words), max_records=5, block_words=2)
            b = publish(parallel, lambda: iter(words), max_records=5, block_words=2,
                        workers=2, window=2)
            self.assertEqual(a, b)
            self.assertEqual(serial.read_bytes(), parallel.read_bytes())
            sources = iter((words, list(reversed(words))))
            with self.assertRaises(ValueError):
                publish(parallel, lambda: iter(next(sources)), max_records=5,
                        block_words=2, workers=2, window=2)
            self.assertEqual(serial.read_bytes(), parallel.read_bytes())
