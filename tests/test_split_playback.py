import pathlib
import shutil
import subprocess
import tempfile
import unittest


class PlaybackTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("g++"), "requires g++")
    def test_cursor(self):
        src = pathlib.Path(__file__).resolve().parents[1] / "interop/gxt_playback_test.cpp"
        with tempfile.TemporaryDirectory() as tmp:
            exe = pathlib.Path(tmp) / "cursor.exe"
            subprocess.run(["g++", "-std=c++20", "-Wall", "-Wextra", "-Werror",
                            src, "-o", exe], check=True, timeout=90)
            subprocess.run([exe], check=True, timeout=10)
