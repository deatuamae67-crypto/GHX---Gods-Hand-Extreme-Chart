import unittest
from ghx_split_range import MaximumRangeReader

class MaximumRangeTest(unittest.TestCase):
    def test_uniform_bytes(self):
        for byte in range(256):
            reader = MaximumRangeReader(bytes([byte]), decision_budget=8)
            result = [reader.bit(32768) for _ in range(8)]
            self.assertEqual(result, [1 - ((byte >> i) & 1) for i in range(7, -1, -1)])
            self.assertTrue(reader.spent)

    def test_budget(self):
        reader = MaximumRangeReader(b"\xff", decision_budget=1)
        self.assertEqual(reader.bit(32768), 0)
        with self.assertRaises(ValueError):
            reader.bit(32768)

    def test_probability(self):
        reader = MaximumRangeReader(b"\x00", decision_budget=1)
        for p in (0, 65536, -1):
            with self.assertRaises(ValueError):
                reader.bit(p)
        self.assertEqual(reader.bit(65535), 1)

if __name__ == "__main__":
    unittest.main()
