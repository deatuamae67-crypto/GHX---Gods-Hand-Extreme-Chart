import unittest
from ghx_split_big_numbers import BigIntegerReader, validate_v4_total

class Scripted:
    def __init__(self, bits):
        self.bits = iter(bits)
    def bit(self, probability):
        assert 1 <= probability <= 65535
        return next(self.bits)

def small(value):
    return format(value.bit_length(), "07b") + (bin(value)[3:] if value > 1 else "")

def encoded(value):
    if value.bit_length() <= 64:
        return "0" + small(value)
    return "1" + small(value.bit_length()-65) + bin(value)[3:]

class BigIntegerTest(unittest.TestCase):
    def test_values(self):
        model = BigIntegerReader(8, max_bits=256)
        for value in (0, 1, 2**64-1, 2**64, 2**70, 2**255+123):
            self.assertEqual(model.read(Scripted(map(int,encoded(value))), 7), value)

    def test_budget(self):
        model = BigIntegerReader(4, max_bits=71)
        with self.assertRaises(ValueError):
            model.read(Scripted(map(int,"1"+small(7))), 0)

    def test_total(self):
        self.assertEqual(validate_v4_total(2**70), 2**70)
        for value in (-1, 2**70+1):
            with self.assertRaises(ValueError):
                validate_v4_total(value)
