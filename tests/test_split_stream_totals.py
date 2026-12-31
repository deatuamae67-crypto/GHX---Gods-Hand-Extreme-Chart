import io
import unittest
import zlib
from ghx_split_header import read_stream_totals, write_declared_totals
from ghx_split_range import MaximumRangeWriter


def payload(n, c):
    writer = MaximumRangeWriter(decision_budget=256)
    write_declared_totals(writer, n, c)
    return writer.finish()


class StreamTests(unittest.TestCase):
    def test_known(self):
        self.assertEqual(payload(12345, 17), bytes([241,126,55,174,0]))

    def test_limits(self):
        for n, c in [(0,1), (1,0), (1,2), (1<<71,1), (1<<70,1<<64), (True,1)]:
            with self.assertRaises(ValueError):
                payload(n, c)

    def test_stream(self):
        class Bounded(io.BytesIO):
            def read(self, size):
                if not 0 < size <= 65536:
                    raise AssertionError("unbounded read")
                return super().read(size)

        for n in [0,1,12345,2**64-1,2**64,2**64+1,2**70]:
            c = min(n, 2**64-1)
            raw = b"GHXB\x04" + payload(n,c) + bytes(200000)
            data = raw + zlib.crc32(raw).to_bytes(4,"little")
            info = read_stream_totals(Bounded(data), max_bytes=len(data))
            self.assertEqual((info["declared_notes"],info["declared_cells"]), (n,c))
            self.assertFalse(info["notes_verified"])
            with self.assertRaises(ValueError):
                read_stream_totals(Bounded(data[:-5]+b"X"+data[-4:]))
