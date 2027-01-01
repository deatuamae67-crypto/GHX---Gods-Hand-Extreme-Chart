import struct
import unittest
import zlib
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import iutk
from chart_stats import report
from writer import Writer


class Formats(unittest.TestCase):
    def test_cells(self):
        head = struct.pack('<IQ', 2, 4)
        body = struct.pack('<iiBBQQ', 0, 0, 0, 1, 2, 2)
        v3 = b'FNC1\x03' + head + body
        v5 = b'FNC1\x05' + head + struct.pack('<QI', 0, 1) + body + bytes(16)
        mask, counts = bytes([0, 3]), bytes([1, 1])
        v4 = (b'FNC1\x04' + bytes([2, 1, 4, 128, 128, 128, 128, 8, 0, 2, 2])
              + struct.pack('<III', 0, zlib.crc32(mask), zlib.crc32(counts)) + mask + counts)
        for data in (v3, v4, v5):
            self.assertEqual(iutk.decode(data), [(0, 0, 2), (0, 1, 2)])
            with self.assertRaises(ValueError):
                iutk.decode(data[:-1])
            with self.assertRaises(ValueError):
                iutk.decode(data[:-1] + bytes([data[-1] ^ 1]))

    def test_zip(self):
        with TemporaryDirectory() as d:
            p = Path(d) / 'song-layered.ghx'
            with p.open('wb') as f:
                w = Writer(f, dict(song=dict(notes=[dict(sectionNotes=[dict(__gh_stream=0)])]), types=[]))
                w.taps(0, 0, [(0, 1), (0, 1)])
                w.taps(0, 1000, [(0, 2)])
            with ZipFile(p.with_suffix('.zip'), 'w') as archive:
                archive.write(p, 'mod/data/' + p.name)
            for path in (p, p.with_suffix('.zip')):
                r = report(path)
                self.assertEqual((r['notes'], r['peak_nps'], r['distinct_times']), ('3', '2', 2))


if __name__ == '__main__':
    unittest.main()
