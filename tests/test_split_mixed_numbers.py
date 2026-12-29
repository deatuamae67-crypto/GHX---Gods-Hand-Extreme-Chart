import unittest
from ghx_split_mixed_numbers import MixedIntegerReader

class Scripted:
    def __init__(self, bits):
        self.bits = iter(bits)
    def bit(self, probability):
        assert 1 <= probability <= 65535
        return next(self.bits)

class MixedTest(unittest.TestCase):
    def test_values(self):
        model = MixedIntegerReader(8, 3)
        for value in (0, 1, 2, 255, 2**64-1):
            bits = format(value.bit_length(), "07b")
            if value > 1:
                bits += bin(value)[3:]
            self.assertEqual(model.read(Scripted(map(int,bits)), (1,2,3)), value)

    def test_collision(self):
        model = MixedIntegerReader(0, 3)
        model.decision(Scripted([1]), (1,2,3), 1)
        self.assertEqual(model.table.states[0] & 1023, 3)

    def test_context_count(self):
        model = MixedIntegerReader(4, 2)
        with self.assertRaises(ValueError):
            model.read(Scripted([]), (1,))
