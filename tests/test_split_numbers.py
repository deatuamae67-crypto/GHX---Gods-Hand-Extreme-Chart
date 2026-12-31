import unittest
from ghx_split_numbers import ContextTable, IntegerReader, mix32, unzigzag

class ScriptedReader:
    def __init__(self, bits):
        self.bits = iter(bits)
    def bit(self, probability):
        assert 1 <= probability <= 65535
        return next(self.bits)

class IntegerTest(unittest.TestCase):
    def test_integer_boundaries(self):
        for value in (0, 1, 2, 3, 255, 256, 2**63, 2**64-1):
            length = value.bit_length()
            bits = [int(x) for x in format(length, "07b")]
            if length > 1:
                bits += [int(x) for x in bin(value)[3:]]
            self.assertEqual(IntegerReader(8).read(ScriptedReader(bits), 17), value)

    def test_invalid_length(self):
        with self.assertRaises(ValueError):
            IntegerReader(4).read(ScriptedReader([1]*7), 0)

    def test_collision(self):
        table = ContextTable(0)
        table.flag(ScriptedReader([1]), 123)
        before = table.states[0]
        table.flag(ScriptedReader([0]), 456)
        self.assertNotEqual(table.states[0], before)
        self.assertEqual(table.states[0] & 1023, 2)

    def test_hash_and_signed(self):
        self.assertEqual(mix32(0), 0)
        self.assertEqual(mix32(1), mix32(2**32+1))
        self.assertEqual([unzigzag(i) for i in range(5)], [0,-1,1,-2,2])
        self.assertEqual(unzigzag(2**64-1), -2**63)
