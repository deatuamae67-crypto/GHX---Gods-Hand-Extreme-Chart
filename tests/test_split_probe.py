import io
import struct
import unittest
import zlib

from ghx_split_probe import inspect_maximum

def envelope(version=4, payload=b"test"):
    body = b"GHXB" + bytes([version]) + payload
    return body + struct.pack("<I", zlib.crc32(body))

class SplitProbeTest(unittest.TestCase):
    def test_versions(self):
        for version in (3, 4):
            data = envelope(version, b"x" * 131073)
            info = inspect_maximum(io.BytesIO(data))
            self.assertEqual(info["bytes"], len(data))
            self.assertEqual(info["legacy_count_encoding"], version == 3)
            self.assertFalse(info["notes_verified"])

    def test_invalid(self):
        data = envelope()
        for bad in (b"", data[:-1], data[:6] + b"!" + data[7:],
                    envelope(2), envelope(5), b"GHX1" + data[4:]):
            with self.assertRaises(ValueError):
                inspect_maximum(io.BytesIO(bad))

    def test_budget(self):
        data = envelope()
        self.assertEqual(inspect_maximum(io.BytesIO(data), max_bytes=len(data))["bytes"], len(data))
        with self.assertRaises(ValueError):
            inspect_maximum(io.BytesIO(data), max_bytes=len(data)-1)

if __name__ == "__main__":
    unittest.main()
