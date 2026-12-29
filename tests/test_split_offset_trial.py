import unittest
from ghx_split_offset_trial import pack_offsets,OffsetDirectory

class OffsetTest(unittest.TestCase):
    def test_spans(self):
        d=OffsetDirectory(pack_offsets([7,3,100]),110)
        self.assertEqual([d.span(i) for i in range(3)],[(0,7),(7,3),(10,100)])
        with self.assertRaises(IndexError):
            d.span(3)
    def test_invalid(self):
        for lengths in ([0],[-1],[2**64]):
            with self.assertRaises(ValueError):
                pack_offsets(lengths)
        with self.assertRaises(ValueError):
            OffsetDirectory(pack_offsets([7]),8)
        with self.assertRaises(ValueError):
            OffsetDirectory(pack_offsets([7])[:-1],7)
    def test_empty(self):
        self.assertEqual(OffsetDirectory(pack_offsets([]),0).count,0)
