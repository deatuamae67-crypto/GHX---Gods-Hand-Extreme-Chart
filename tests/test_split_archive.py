import tempfile
import unittest
import warnings
import zipfile
from pathlib import Path
from ghx_split_archive import inspect_archive
from test_split_header import fixture

class ArchiveTest(unittest.TestCase):
    def test_raw_and_zip(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "chart.ghx"
            path.write_bytes(fixture())
            self.assertEqual(inspect_archive(path)["declared_notes"], 12345)
            with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as z:
                z.writestr("notes.bin", fixture())
            result = inspect_archive(path)
            self.assertEqual(result["container"], "zip")
            self.assertEqual(result["declared_cells"], 17)
            self.assertFalse(result["notes_verified"])
            with self.assertRaises(ValueError):
                inspect_archive(path, max_bytes=10)

    def test_duplicate(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "chart.ghx"
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                with zipfile.ZipFile(path, "w") as z:
                    z.writestr("notes.bin", fixture())
                    z.writestr("notes.bin", fixture())
            with self.assertRaises(ValueError):
                inspect_archive(path)
