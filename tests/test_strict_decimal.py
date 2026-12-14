"""GHXS v7 must preserve lexical properties and every physical slot."""
import hashlib
import io
from pathlib import Path
import random
import tempfile
import unittest

import compact_explicit_header_research as header
import extended_explicit_id_research as codecs
import ghx
import strict_columns_research as cols
import strict_decimal_research as dec
import strict_storage_research as storage


def literal(entries):
    return b''.join(ghx.RECORD.pack(len(note)+4, section)+note for section, note in entries)


def exercise(test, notes, rates):
    raw = literal([(i if i % 2 else 0xffffffff, note) for i, note in enumerate(notes)])
    for rate in rates:
        for paired in (False, True):
            packed = dec.forward(raw, len(notes), rate, paired=paired)
            test.assertEqual(dec.inverse(packed, len(notes), len(raw), paired=paired), raw)


class DecimalDictionary(unittest.TestCase):
    def test_exact_fallback_and_boundaries(self):
        notes = [
            b'[0,0,0]', b'[0,0,0]', b'[0.1000,0,0]', b'[3.00,1,1e1,"\\u03a9,alt"]',
            b'[ 4 , 5 , null, { "a" : [1,2,3]} ]', b'[\t4.0\n,\r\n5\t,1]',
            b'[2147483647.99999999999999,999999999,0]', b'[0,0,0]',
            b'[2147483648,1,0]', b'[7.123456789012345,0,0]', b'[1.10e+2,1,0]',
            b'[-0,3,-1]', b'[00,1,0]', b'[1.,1,2]', b'[1,1000000000,1]',
            b'[0.99999999999999,9,0]', b'[0.00000000000001,1,1]', b'[1,-2,3]',
            b'[1,1,"literal"]', b'[1,1,"literal"]', bytes(range(256)),
            b'['+b'3'*(cols.MAX_NOTE-2)+b']',
        ]
        exercise(self, notes, (None, 1, 3, 137, 1024, 14999, 15000))
        self.assertIsNone(dec._parse(b'[2e3,1,0]'))
        self.assertEqual(dec._parse(b'[3.000, 55,0]')[:4], (3, 0, 3, 55))
        self.assertEqual(dec._parse(b'[10,4,0]')[-1], b'')

    def test_random_decimal_carries_and_all_precisions(self):
        rng = random.Random(142)
        notes = []
        for i in range(4096):
            p = rng.randrange(15)
            ts = str(rng.randrange(1 << 31))
            if p:
                ts += '.' + str(rng.randrange(10**p)).zfill(p)
            gaps = [rng.choice(('', ' ', '\r\n  ', '\t')) for _ in range(4)]
            notes.append(f'[{gaps[0]}{ts}{gaps[1]},{gaps[2]}{i%8}{gaps[3]},0]'.encode())
        exercise(self, notes, (None, 1, 69, 173, 15000))

    def test_boundary_state_is_only_the_first_position(self):
        encode_state = cols.PrefixState()
        decode_state = cols.PrefixState()
        for first in (10, 1060, 0, None, 310, 2147483647, 0):
            head = b'[1e2,1,0]' if first is None else b'[%d,0,0]' % first
            raw = literal([(0, head), (0, b'[77.25,4,0]')])
            wire = dec.forward(raw, 2, 15000, state=encode_state)
            self.assertEqual(encode_state.first, first or 0)
            self.assertEqual(dec.inverse(wire, 2, len(raw), state=decode_state), raw)
            self.assertEqual(decode_state.first, first or 0)

    def test_exact_literal_and_rate_coding(self):
        # Rate 1, section 0, grid 0, one decimal, error +3, lane 2,
        # suffix symbol zero. The tail has no run count or reference to a head.
        note = b'[0.3,2,0]'
        raw = literal([(0, note)])
        expected = bytes((1, 0, 1, 1, 6, 2, 0, 2))+b'0]'
        self.assertEqual(dec.forward(raw, 1, 1), expected)
        self.assertEqual(dec.inverse(expected, 1, len(raw)), raw)
        exponent = b'[1e1,1,0]'
        raw = literal([(0, exponent), (1, exponent)])
        fallback = dec.forward(raw, 2, 15000)
        self.assertEqual(fallback.count(exponent), 2)
        self.assertEqual(dec.inverse(fallback, 2, len(raw)), raw)

    def test_reject_malformed_columns(self):
        raw = literal([(0, b'[0.3,2,0]')])
        good = dec.forward(raw, 1, 1)
        for pos, value in ((0, 0), (0, 15001), (2, 0), (2, 2), (3, 15), (3, 16),
                           (4, 1 << 31), (5, 1000000000), (6, 1), (7, cols.MAX_NOTE+1)):
            data = good[:pos]+cols.varint(value)+good[pos+1:]
            with self.subTest(pos=pos, value=value), self.assertRaises(ValueError):
                dec.inverse(data, 1, len(raw))
        redundant = bytes((1, 0, 0, 0, 0, 0, 0, len(raw)-8))+raw[8:]
        for data in (b'', good+b'x', good[:-1], b'\x81\0'+good[1:], b'\xff'*5, redundant):
            with self.assertRaises(ValueError):
                dec.inverse(data, 1, len(raw))
        for size in (len(raw)-1, len(raw)+1, 8, 1 << 24):
            with self.assertRaises(ValueError):
                dec.inverse(good, 1, size)
        for n in (0, 2, 4097):
            with self.assertRaises(ValueError):
                dec.forward(raw, n)
        for malformed in (raw[:-1], raw+b'x', bytes(12)):
            with self.assertRaises(ValueError):
                dec.forward(malformed, 1)

    def test_ranked_and_partial_pages(self):
        notes = [b'[%d.000, %d, 0]' % ((i*271)%257, i%3) for i in range(4105)]
        raw = b''.join(ghx.RECORD.pack(0, len(n))+n for n in notes)
        for mode in ('columns', 'columns-literal', 'front-literal'):
            for payload, _ in header.direct_candidates(raw, strides=(256, 1024, 65536), packing=mode,
                                                       compressor=lambda data: (0, data)):
                frame = b'\x38'+cols.varint(len(notes))+cols.varint(len(raw))+ghx.digest(raw)+payload
                for ranked in (False, True):
                    encoded = cols.transform(frame, ranked=ranked, decimal_columns=True)
                    self.assertEqual(cols.transform(encoded, inverse=True, ranked=ranked,
                                                    decimal_columns=True), frame)


class DecimalTransport(unittest.TestCase):
    def test_direct_json_and_binding(self):
        try:
            import zstandard as zstd
            codecs.zstd()
            codecs.brotli()
        except (ImportError, RuntimeError) as exc:
            self.skipTest(str(exc))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            notes = []
            expected = hashlib.sha256()
            for i in range(1027):
                whole, frac = divmod((i//3)*15000, 137)
                note = b'[ %d.%012d,\r\n %d , 0]' % (whole, (frac*10**12+68)//137, (i//2)%8)
                notes.append(note)
                expected.update(ghx.RECORD.pack(0, len(note))+note)
            source = root/'source.json'
            source.write_bytes(b'{"song":{"notes":[{"sectionNotes":['+b','.join(notes)+b']}]}}')
            target = root/'new.ghxs'
            report = storage.build(source, target, len(notes), decimal_columns=True, align_rows=513,
                                   expected=expected.hexdigest())
            self.assertEqual(report['ghxs_version'], 7)
            self.assertEqual(report['packing'], 'columns-literal')
            self.assertTrue(report['occurrence_conformance']['source_note_bytes'])
            self.assertEqual(report['explicit_ids'], len(notes))
            self.assertGreaterEqual(report['logical_id_bits'], len(notes))
            self.assertLess(report['stored_bytes'], min(t['stored_bytes'] for t in report['trials']
                                                        if t['ghxs_version'] != 7))
            data = target.read_bytes()
            projection = zstd.ZstdDecompressor().decompress(data[38:])
            self.assertEqual(data[:5], storage.DECIMAL_MAGIC)
            self.assertEqual(data[6:38], ghx.digest(data[:6]+ghx.digest(projection)))
            with storage.open_view(target, len(notes)) as view:
                self.assertEqual([view.record_at(i) for i in range(len(notes))], [(0, n) for n in notes])
            with storage.open_view(target, len(notes)) as view:
                body = io.BytesIO()
                storage._project(view.reader, body, storage._LAYERED_DECIMAL, bool(data[5] & 4))
            carried = body.getvalue()
            self.assertNotEqual(projection, carried)
            controls = data[:5]+bytes((data[5] | 8,))
            binding = ghx.digest(controls + ghx.digest(carried))
            compress = zstd.ZstdCompressor(write_checksum=True).compress
            inner = compress(carried)
            nested = root/'nested.ghxs'
            nested.write_bytes(controls + binding + compress(inner))
            with storage.open_view(nested, len(notes)) as view:
                self.assertEqual(view.audit(expected.hexdigest())['explicit_ids'], len(notes))
                self.assertEqual([view.record_at(i) for i in range(len(notes))], [(0, n) for n in notes])
            for broken in (inner, compress(inner+b'x'), compress(compress(inner)), compress(inner[:-1])):
                nested.write_bytes(controls + binding + broken)
                with self.assertRaises(ValueError):
                    storage.unpack(nested, root/'never.ghxo', len(notes))
                self.assertFalse((root/'never.ghxo').exists())
            for bad in (data[:-1], data+b'x', data[:5]+bytes((data[5] | 8,))+data[6:],
                        data[:6]+bytes(32)+data[38:], data[:4]+b'\x06'+data[5:]):
                damaged = root/'bad.ghxs'
                damaged.write_bytes(bad)
                with self.assertRaises(ValueError):
                    storage.unpack(damaged, root/'forbidden.ghxo', len(notes))
                self.assertFalse((root/'forbidden.ghxo').exists())
            with self.assertRaises(ValueError):
                storage.build(source, root/'whole.ghxo.zst', len(notes), decimal_columns=True, ghxs=False)
