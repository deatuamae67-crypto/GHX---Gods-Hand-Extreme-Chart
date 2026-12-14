"""GHXS v10 optional compact decimal properties and exact ID Gray filter."""
import hashlib
import io
from pathlib import Path
import random
import tempfile
import unittest

import compact_global_ordinal_research as compact
import ghx
import strict_columns_research as columns
import strict_decimal_research as decimal
import strict_envelope_research as envelope
import strict_storage_research as storage


def dictionary(entries):
    return b''.join(ghx.RECORD.pack(4+len(note), section)+note for section, note in entries)


def numbers(*values):
    return b''.join(map(columns.varint, values))


class CompactProperties(unittest.TestCase):
    def test_numeric_suffixes_are_lexical(self):
        for text in (b'', b']', b'0]', b'1.200]', b'-0.00e+05]', b'-12.890E-003]', b'9'*65535+b']',
                     b'1, "other"]', b'0,"\xc3\xa0"]', b' 5 ]', b'9.8e7', b'-1,["x"]]'):
            with self.subTest(text=text[:24]):
                wire = decimal._suffix(text)
                code, start = columns.read_var(wire, 0)
                recovered, end = decimal._read_suffix(wire, start, code, True)
                self.assertEqual((text, len(wire)), (recovered, end))
        self.assertEqual(decimal._suffix(b'12.0]'), b'\x09\x21\x0a')
        self.assertEqual(decimal._suffix(b'2]'), b'\x03\x02')
        self.assertEqual(decimal._suffix(b' 2]'), b'\x06 2]')

    def test_single_key_canonical_properties(self):
        raw = dictionary([(0, b'[0,0,0]')])
        prefix = numbers(15000, 1, 1, 0, 0)
        wire = prefix+b'\x00\x03\x00'
        self.assertEqual(decimal.forward(raw, 1, 15000, paired=True, dense=True), wire)
        self.assertEqual(decimal.inverse(wire, 1, len(raw), paired=True, dense=True), raw)
        for bad in (prefix+b'\0\x03\x10', prefix+b'\0\x03\x0f', prefix+b'\0\x03\xff',
                    prefix+b'\0\x04' + b'0]', prefix+b'\x0f\0\0\x03\0',
                    prefix+b'\x1f\x03\0', prefix+b'\0'+numbers(1 << 29), prefix, wire[:-1],
                    numbers(15000, 0, 0, 1, 0, 0, 0, 3, 0)):
            with self.subTest(data=bad), self.assertRaises(ValueError):
                decimal.inverse(bad, 1, len(raw), paired=True, dense=True)
        for op, args in ((decimal.forward, (raw, 1)), (decimal.inverse, (wire, 1, len(raw)))):
            with self.assertRaises(ValueError):
                op(*args, dense=True)
        with self.assertRaises(ValueError):
            envelope.expand(b'\x5c\x01\x0fabc')
        with self.assertRaises(ValueError):
            envelope.expand(b'\x7c\x01\x0f\x80\x05abc', paired=True)

    def test_changing_sections_and_escape_values(self):
        notes = [b'[1.23456789012345,0,1.2340e+03]', b'[0,999999999,0]',
                 b'[ 4.500 , 8 ,0, "combined"]', b'[-3,0,8]', b'[2,1,-1E-003]',
                 b'[2147483648,1,1]', b'[0,0,1,{"text":"\xc3\xa7"}]']
        for sections in ([0]*len(notes), [0xffffffff]*len(notes), list(range(len(notes)))):
            raw = dictionary(zip(sections, notes))
            for rate in (1, 176, 15000):
                wire = decimal.forward(raw, len(notes), rate, paired=True, dense=True)
                self.assertEqual(decimal.inverse(wire, len(notes), len(raw), paired=True, dense=True), raw)
        raw = dictionary((i, b'[%d,%d,%d]' % (i, i, i)) for i in range(4096))
        wire = decimal.forward(raw, 4096, 15000, paired=True, dense=True)
        self.assertEqual(decimal.inverse(wire, 4096, len(raw), paired=True, dense=True), raw)

    def test_gray_filter_preserves_slots_tail_and_page_marker(self):
        rng = random.Random(93844)
        for width in range(1, 13):
            for count in (1, 7, 8, 15, 16, 24, 255, 256, 511, 519):
                pages = []
                expected = bytearray()
                for first in range(0, count, 256):
                    n = min(count-first, 256)
                    raw = rng.randbytes((n*width+7)//8)
                    pages.append(b'\0'+raw)
                    expected.append(0)
                    groups = n//8
                    for bit in range(width):
                        plane = raw[bit*groups:(bit+1)*groups]
                        for i, current in enumerate(plane):
                            following = plane[i+1] if i+1 < groups else 0
                            mask = (current >> 1) | ((following & 1) << 7)
                            expected.append(current ^ mask if width > 1 else current)
                    expected += raw[groups*width:]
                wire = b''.join(pages)
                filtered = columns._gray(wire, count, width, 256, False)
                self.assertEqual(filtered, expected)
                self.assertEqual(columns._gray(filtered, count, width, 256, True), wire)


class SharedProjection(unittest.TestCase):
    def test_shared_results_match_separate_passes_and_all_replays(self):
        import zstandard as zstd
        compress = zstd.ZstdCompressor(write_checksum=True).compress
        notes = [b'[%d.%06d,%d,%d]' % (300-i, i, i%19, i*10) if i%7 else b'[-2,1,0]'
                 for i in range(231)]
        with tempfile.TemporaryDirectory() as tmp:
            src, path, candidate = [Path(tmp)/s for s in ('input.json', 'test.ghxs', 'probe.ghxs')]
            src.write_bytes(b'{"song":{"notes":[{"sectionNotes":['+b','.join(notes)+b']}]}}')
            info = storage.build(src, path, maximum=True, align_rows=19, packing='columns-literal')
            self.assertGreaterEqual(info['reused_projections'], 3)
            with storage.open_view(path) as base:
                for ranked in (False, True):
                    for fmt in (5, storage._LAYERED_DECIMAL):
                        plain, hashed = io.BytesIO(), io.BytesIO() if fmt == 5 else None
                        storage._project(base.reader, io.BytesIO(), fmt, ranked, plain=plain, hashed=hashed)
                        for wire, projection in ((plain, fmt-1), (hashed, 3)):
                            if wire is not None:
                                expected = io.BytesIO()
                                storage._project(base.reader, expected, projection, ranked)
                                self.assertEqual(wire.getvalue(), expected.getvalue())
                    for layered in (False, True):
                        fmt = storage._PAIRED+layered
                        body = io.BytesIO()
                        storage._project(base.reader, body, fmt, ranked, True, slim=True, dense=True)
                        flags = compact.STRIDES.index(base.stride) | 48 | (ranked*4) | (layered*8)
                        header = storage.SLIM_MAGIC+bytes((flags,))
                        raw = body.getvalue()
                        binding = hashlib.sha256(header+hashlib.sha256(raw).digest()).digest()
                        candidate.write_bytes(header+binding+compress(compress(raw) if layered else raw))
                        with storage.open_view(candidate) as view:
                            self.assertEqual(view.record_hash, base.record_hash)
                            for i in range(view.blocks):
                                self.assertEqual(view.reader.block_payload(i), base.reader.block_payload(i))


if __name__ == '__main__':
    unittest.main()
