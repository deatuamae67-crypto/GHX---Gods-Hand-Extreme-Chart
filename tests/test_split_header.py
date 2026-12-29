import struct
import unittest
import zlib
from ghx_split_header import read_declared_totals

def fixture():
    body = b"GHXB\x04" + bytes([241,126,55,174,0])
    return body + struct.pack("<I", zlib.crc32(body))

class HeaderTest(unittest.TestCase):
    def test_synthetic_header(self):
        info = read_declared_totals(fixture())
        self.assertEqual(info["declared_notes"], 12345)
        self.assertEqual(info["declared_cells"], 17)
        self.assertFalse(info["notes_verified"])

    def test_crc(self):
        with self.assertRaises(ValueError):
            read_declared_totals(fixture()[:-1])
