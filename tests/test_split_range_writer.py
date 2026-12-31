import random
import unittest
from ghx_split_range import MaximumRangeReader, MaximumRangeWriter


class WriterTests(unittest.TestCase):
    def test_known_uniform_prefix(self):
        for byte in range(256):
            writer = MaximumRangeWriter(decision_budget=8)
            for shift in reversed(range(8)):
                writer.bit(32768, 1 - ((byte >> shift) & 1))
            self.assertEqual(writer.finish(), bytes([byte, 0]))

    def test_extremes(self):
        rng = random.Random(251)
        pairs = [(rng.choice([1, 65535, rng.randrange(1, 65536)]), rng.randrange(2))
                 for _ in range(20000)]
        writer = MaximumRangeWriter(decision_budget=len(pairs))
        for p, bit in pairs:
            writer.bit(p, bit)
        reader = MaximumRangeReader(writer.finish(), decision_budget=len(pairs))
        for p, bit in pairs:
            self.assertEqual(reader.bit(p), bit)
        self.assertTrue(reader.spent)
        with self.assertRaises(ValueError):
            writer.bit(1, 0)

    def test_invalid(self):
        writer = MaximumRangeWriter(decision_budget=1)
        for args in [(0, 1), (65536, 0), (1, 2)]:
            with self.assertRaises(ValueError):
                writer.bit(*args)
        self.assertEqual(writer.remaining, 1)
