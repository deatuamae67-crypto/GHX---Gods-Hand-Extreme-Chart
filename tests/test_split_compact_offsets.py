import unittest
from ghx_split_compact_offsets import encode_offsets,CompactOffsets

class CompactOffsetsTest(unittest.TestCase):
    def test_widths(self):
        for width in range(1,9):
            total=(1<<(8*width))-1
            lengths=[1,total-1]
            raw=encode_offsets(lengths)
            index=CompactOffsets(raw,total)
            self.assertEqual(index.width,width)
            self.assertEqual(index.span(0),(0,1))
            self.assertEqual(index.span(1),(1,total-1))
            self.assertEqual(len(raw),5+3*width)
            if width<8:
                self.assertEqual(CompactOffsets(encode_offsets([total+1]),total+1).width,width+1)

    def test_invalid(self):
        raw=encode_offsets([2,3])
        for damaged in (raw[:-1],raw+b"x",raw[:4]+b"\x00"+raw[5:],raw[:6]+b"\x00"+raw[7:]):
            with self.assertRaises(ValueError):
                CompactOffsets(damaged,5)
        with self.assertRaises(ValueError):
            CompactOffsets(raw,6)
        with self.assertRaises(IndexError):
            CompactOffsets(raw,5).span(2)

    def test_empty(self):
        self.assertEqual(CompactOffsets(encode_offsets([]),0).count,0)
