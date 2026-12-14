"""GHXS v3 restores exactly the original compact frames, IDs and dictionary bytes."""
import hashlib
from pathlib import Path
import random
import tempfile
import unittest

import compact_explicit_header_research as header
import explicit_id_profile_research as ids
import explicit_ordinal_research as explicit
import ghx
import ghx_paged as paged
import strict_columns_research as cols
import strict_storage_research as storage


def literal_dictionary(entries):
    return b''.join(ghx.RECORD.pack(4+len(note), section)+note for section, note in entries)


class Columns(unittest.TestCase):
    def test_dictionary_exact_bytes(self):
        notes = [b'[1,0,0]', b'[1,0,0]', b'[0.0200e+2,1,1,"a,b"]', b'[0000,4]',
                 b'[-0,3,-1]', b'[ 4 , 5 , null, { "a" : [1,2,3]} ]', b'[]', b'{}', b'0', b'["x"]',
                 b'[2147483647,3,150]', b'[0,1,0]', b'[2147483647.5,2,0]', b'[2147483648,1,0]',
                 b'[1234567890123456789012345,0,1]', b'[0,2,1,"\\u0000"]', bytes(range(256)),
                 b'['+b'3'*(cols.MAX_NOTE-2)+b']']
        entries = [(0xffffffff if j % 2 else j, n) for j, n in enumerate(notes)]
        raw = literal_dictionary(entries)
        filtered = cols._forward(raw, len(entries))
        self.assertEqual(cols._inverse(filtered, len(entries), len(raw)), raw)
        self.assertEqual(cols._prefix(b'[2147483647e-20,0]'), (2147483647, b'e-20,0]'))
        self.assertIsNone(cols._prefix(b'[2147483648]')[0])
        self.assertIsNone(cols._prefix(b'[01]')[0])

    def test_noncanonical_dictionaries(self):
        raw = literal_dictionary([(0, b'[0,0,0]')])
        valid = cols._forward(raw, 1)
        for data in (valid[:-1], valid+b'0', b'\x80\x00'+valid[1:], b'\xff'*5,
                     b'\0\x02'+valid[2:], b'\0\0\x07[0,0,0]\0\0', b'\0\x01\xff\xff\xff\xff\x0f'):
            with self.subTest(data=data), self.assertRaises(ValueError):
                cols._inverse(data, 1, len(raw))

    def test_every_width_partial_and_multiple_pages(self):
        rng = random.Random(631)
        for width in range(1, 13):
            for count in (1, 7, 8, 9, 255, 256, 257, 259, 511, 512, 518):
                with self.subTest(width=width, count=count):
                    values = [rng.randrange(1 << width) for _ in range(count)]
                    wire = b''.join(b'\0'+ids.pack_ids(values[i:i+256], width) for i in range(0, count, 256))
                    filtered = cols._planes(wire, count, width, 256, False)
                    self.assertEqual(cols._planes(filtered, count, width, 256, True), wire)
                    self.assertEqual(len(filtered), len(wire))
                    groups = min(count, 256)//8
                    for bit in range(width):
                        for group in range(groups):
                            expected = sum(((values[8*group+j] >> bit) & 1) << j for j in range(8))
                            self.assertEqual(filtered[1+bit*groups+group], expected)

    def test_rank_remaps_each_id_and_restores_first_use(self):
        def pages(values, width):
            return b''.join(b'\0'+ids.pack_ids(values[i:i+256], width) for i in range(0, len(values), 256))

        rng = random.Random(23174)
        for width in range(1, 13):
            keys = 1 << width
            entries = [(i, b'[%d.%06d,0,0]' % ((keys-i)//2, i)) for i in range(keys)]
            entries[0] = (0xffffffff, b'[2147483647,3,200.0]')
            entries[1] = (1, b'[-38,0,0]')
            if keys > 2:
                entries[2] = (17, b'[2147483648,3,200.0]')
                entries[3] = (18, b'[0,3,200]')
            order = sorted(range(keys), key=lambda i: cols._prefix(entries[i][1])[0] or 0)
            rank = {key: i for i, key in enumerate(order)}
            values = list(range(keys)) + [rng.randrange(keys) for _ in range(263)]
            source = literal_dictionary(entries), pages(values, width)
            with self.subTest(width=width):
                filtered = cols._rank(*source, keys, len(values), width, 256, False)
                self.assertEqual(filtered[0], literal_dictionary(entries[i] for i in order))
                self.assertEqual(filtered[1], pages([rank[v] for v in values], width))
                self.assertEqual(cols._rank(*filtered, keys, len(values), width, 256, True), source)
                self.assertEqual(len(filtered[1]), len(source[1]))

    def test_reject_invalid_rank_and_padding(self):
        keys = [(0, b'[0,0,0]'), (1, b'[0.5,0,0]'), (2, b'[2,1,0]')]
        raw = literal_dictionary(keys)
        valid = b'\x00\x24'  # 0,1,2 at two bits per occurrence
        self.assertEqual(cols._rank(raw, valid, 3, 3, 2, 256, True), (raw, valid))
        for dictionary, page in (
                (literal_dictionary(keys[::-1]), valid),  # decreasing integer prefix
                (raw, b'\x00\x21'),  # unstable order in the tie at prefix zero
                (raw, b'\x00\x04'),  # key 2 never used
                (raw, b'\x00\x34'),  # ID 3 is outside this dictionary
                (raw, b'\x00\x64'),  # padding changed
                (raw, b'\x01\x24'), (raw, valid[:-1]), (raw, valid+b'\x00'), (raw[:-1], valid)):
            with self.subTest(page=page), self.assertRaises(ValueError):
                cols._rank(dictionary, page, 3, 3, 2, 256, True)

    def test_ranked_projection_uses_no_extra_id_bits(self):
        notes = [b'[%d,1,0]' % (2+((i*2654435761 ^ (i >> 5)) % 1024)) for i in range(66001)]
        raw = b''.join(ghx.RECORD.pack(0, len(n))+n for n in notes)
        payload, _ = next(iter(header.direct_candidates(raw, strides=(65536,), packing='columns-literal')))
        frame = b'\x38'+cols.varint(len(notes))+cols.varint(len(raw))+hashlib.sha256(raw).digest()+payload
        filtered = cols.transform(frame, ranked=True)
        self.assertNotEqual(cols.transform(frame), filtered)
        self.assertEqual(cols.transform(filtered, ranked=True, inverse=True), frame)

    def test_projected_frames(self):
        raw = b''.join(ghx.RECORD.pack(i//491, len(note))+note
                       for i in range(1031) for note in [b'[%d.%04d,%d,0]' % (i, i*7, i % 8)])
        digest = hashlib.sha256(raw).digest()
        for packing in ('columns', 'columns-literal', 'front-literal'):
            # No native codec dependencies are required for these literal trials.
            for payload, _ in header.direct_candidates(raw, strides=(256, 1024, 65536),
                                                       packing=packing, compressor=lambda data: (0, data)):
                frame = b'\x38'+cols.varint(1031)+cols.varint(len(raw))+digest+payload
                encoded = cols.transform(frame)
                self.assertEqual(cols.transform(encoded, inverse=True), frame)
                for bad in (b'', encoded[:32], b'\x35'+encoded[1:], encoded[:1]+b'\xff'*5+encoded[6:]):
                    with self.assertRaises(ValueError):
                        cols.transform(bad, inverse=True)

    def check_single_hash(self, original, result, expected, n):
        import zstandard as zstd
        short = original.with_name('short.ghxs')
        info = storage.pack(original, short, optimize=True, single_hash=True)
        a, b = result.read_bytes(), short.read_bytes()
        self.assertEqual(info['ghxs_version'], 6)
        self.assertEqual(info['record_sha256'], expected)
        self.assertEqual(info['stored_bytes'], len(a)-32)
        self.assertEqual(b[5], a[5] | (8 if a[4] == 5 else 0))
        self.assertEqual(b[38:], a[70:])
        decode = zstd.ZstdDecompressor().decompress
        projection = decode(decode(b[38:])) if b[5] & 8 else decode(b[38:])
        self.assertEqual(b[6:38], ghx.digest(b[:6]+ghx.digest(projection)))
        with storage.open_view(short, n) as view, explicit.View(original, n) as source:
            self.assertEqual(view.audit(expected)['explicit_ids'], n)
            self.assertEqual(view.stride, source.stride)
            for i in range(source.blocks):
                self.assertEqual(source.reader.block_payload(i), view.reader.block_payload(i))
        damaged = short.with_name('bad-short.ghxs')
        for data in (b[:37], b[:-1], b+b'x', b[:6]+bytes(32)+b[38:],
                     b[:5]+bytes((b[5] ^ 8,))+b[6:], b[:5]+bytes((b[5] | 16,))+b[6:]):
            damaged.write_bytes(data)
            with self.assertRaises(ValueError):
                storage.unpack(damaged, short.with_name('forbidden'))
        with self.assertRaises(ValueError):
            storage.unpack(short, short.with_name('forbidden'), n-1)
        self.assertFalse(short.with_name('forbidden').exists())

    def test_derived_checksums_multi_frame(self):
        try:
            import zstandard
        except ImportError as exc:
            self.skipTest(str(exc))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src, base, original, result = (root / f for f in ('a.json', 'a.ghx', 'a.ghxo', 'a.ghxs'))
            notes = [b'[%d.%06d,%d,0,"a,b"]' % (i//2, (i//2)*7, (i//2)%8) for i in range(3099)]
            src.write_bytes(b'{"song":{"notes":[{"sectionNotes":['+b','.join(notes)+b']}]}}')
            expected = hashlib.sha256(b''.join(ghx.RECORD.pack(0, len(n))+n for n in notes)).hexdigest()
            paged.pack(src, base, 'fast', 1 << 20, 16, False, len(notes), False, True)
            explicit.build(base, original, local_stride=256, version=6, packing='columns-literal',
                           align_rows=1025, merge_source_blocks=True)
            info = storage.pack(original, result, optimize=True, derive_digests=True)
            self.assertEqual(info['ghxs_version'], 4)
            self.check_single_hash(original, result, expected, len(notes))
            self.assertEqual(info['blocks'], 4)
            self.assertEqual(info['record_sha256'], expected)
            self.assertEqual(info['stored_bytes'], min(t['stored_bytes'] for t in info['trials']))
            with storage.open_view(result, len(notes)) as restored, explicit.View(original) as before:
                for block in range(info['blocks']):
                    self.assertEqual(restored.reader.block_payload(block), before.reader.block_payload(block))
                self.assertEqual(restored.audit(expected)['explicit_ids'], len(notes))
            wire = result.read_bytes()
            body = zstandard.ZstdDecompressor().decompress(wire[70:])
            damaged = root / 'damaged.ghxs'
            for prefix, changed in ((wire[:6]+bytes(32), body), (wire[:38], body[:-1]),
                                    (wire[:38], body+b'x'), (wire[:38], body[:-1]+bytes([body[-1] ^ 1]))):
                binding = hashlib.sha256(prefix+hashlib.sha256(changed).digest()).digest()
                damaged.write_bytes(prefix+binding+zstandard.ZstdCompressor(write_checksum=True).compress(changed))
                with self.assertRaises(ValueError):
                    storage.unpack(damaged, root / 'never')
                self.assertFalse((root / 'never').exists())
            with self.assertRaises(ValueError):
                storage.pack(original, root/'never', derive_digests=True)
            with self.assertRaises(ValueError):
                storage.unpack(result, root/'never', len(notes)-1)

    def test_dictionary_predictor_is_local_and_exact(self):
        encode, decode = cols.PrefixState(), cols.PrefixState()
        # The second value in a dictionary must never seed the next one.
        for note, expected in ((b'[2147483647,3,200.0]', 2147483647), (b'[0,1,1]', 0),
                               (b'[2147483647.5,0,9]', 2147483647), (b'[1,0,0]', 1),
                               (b'[-23,0,0]', 0), (b'[0000,0,0]', 0), (b'[9,0,0]', 9)):
            raw = literal_dictionary([(2, note), (0, b'[77,0,0]')])
            filtered = cols._forward(raw, 2, encode)
            self.assertEqual(cols._inverse(filtered, 2, len(raw), decode), raw)
            self.assertEqual(encode.first, expected)
            self.assertEqual(decode.first, expected)
        self.assertEqual(cols.PrefixState().first, 0)

    def test_layered_checks_and_byte_exact_inverse(self):
        try:
            import zstandard as zstd
        except ImportError as exc:
            self.skipTest(str(exc))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src, base, original, result = (root / f for f in ('a.json', 'a.ghx', 'a.ghxo', 'a.ghxs'))
            notes = [b'[%d,%d,0]' % (32*(i//64), i%8) for i in range(66001)]
            src.write_bytes(b'{"song":{"notes":[{"sectionNotes":['+b','.join(notes)+b']}]}}')
            expected = hashlib.sha256(b''.join(ghx.RECORD.pack(0, len(n))+n for n in notes)).hexdigest()
            paged.pack(src, base, 'fast', 4 << 20, 16, False, len(notes), False, True)
            explicit.build(base, original, version=6, packing='columns-literal',
                           align_rows=1024, merge_source_blocks=True)
            info = storage.pack(original, result, optimize=True, derive_digests=True)
            self.assertEqual(info['ghxs_version'], 5)
            self.check_single_hash(original, result, expected, len(notes))
            self.assertEqual(info['blocks'], 65)
            self.assertEqual(info['record_sha256'], expected)
            self.assertLess(info['stored_bytes'], min(t['stored_bytes'] for t in info['trials']
                                                     if t['ghxs_version'] != 5))
            with storage.open_view(result, len(notes)) as restored, explicit.View(original) as before:
                self.assertEqual(restored.audit(expected)['explicit_ids'], len(notes))
                for block in range(info['blocks']):
                    self.assertEqual(restored.reader.block_payload(block), before.reader.block_payload(block))
                for i in (0, 1023, 1024, 65535, 65536, 66000):
                    self.assertEqual(restored.record_at(i), (0, notes[i]))
            wire = result.read_bytes()
            inner = zstd.ZstdDecompressor().decompress(wire[70:])
            body = zstd.ZstdDecompressor().decompress(inner)
            self.assertEqual(info['inner_bytes'], len(inner))
            self.assertEqual(wire[38:70], hashlib.sha256(wire[:38]+hashlib.sha256(body).digest()).digest())
            damaged = root / 'damaged.ghxs'
            compress = zstd.ZstdCompressor(write_checksum=True).compress
            for bad_inner in (inner[:-1], inner+b'0', inner+inner, compress(inner),
                              bytes(storage.MAX_INNER_FRAME+1), zstd.ZstdCompressor().compress(body),
                              compress(body[:-1]), compress(body+b'x')):
                damaged.write_bytes(wire[:70]+compress(bad_inner))
                with self.assertRaises(ValueError):
                    storage.unpack(damaged, root / 'never')
                self.assertFalse((root / 'never').exists())
            with self.assertRaises(ValueError):
                storage.unpack(result, root/'never', len(notes)-1)

    def test_storage_and_exact_record_identity(self):
        try:
            import zstandard
        except ImportError as exc:
            self.skipTest(str(exc))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src, base, original, result = (root / f for f in ('a.json', 'a.ghx', 'a.ghxo', 'a.ghxs'))
            notes = [b'[%d.%04d,%d,0]' % (i//2, (i//2)*7, (i//2)%8) for i in range(8191)]
            src.write_bytes(b'{"song":{"notes":[{"sectionNotes":['+b','.join(notes)+b']}]}}')
            expected = hashlib.sha256(b''.join(ghx.RECORD.pack(0, len(n))+n for n in notes)).hexdigest()
            paged.pack(src, base, 'fast', 1 << 20, 16, False, len(notes), False, True)
            explicit.build(base, original, local_stride=256, version=6, packing='columns-literal')
            info = storage.pack(original, result, optimize=True, try_columns=True)
            self.assertEqual(info['ghxs_version'], 3)
            self.assertEqual(info['record_sha256'], expected)
            self.assertLess(info['stored_bytes'], min(t['stored_bytes'] for t in info['trials']
                                                     if t['ghxs_version'] != 3))
            with storage.open_view(result) as restored, explicit.View(original) as before:
                self.assertEqual(restored.reader.block_payload(0), before.reader.block_payload(0))
                self.assertEqual(restored.audit(expected)['explicit_ids'], len(notes))
                self.assertEqual([restored.record_at(i) for i in range(len(notes))], [(0, n) for n in notes])
            wire = result.read_bytes()
            body = zstandard.ZstdDecompressor().decompress(wire[70:])
            damaged = root / 'damaged.ghxs'
            for changed in (body[:-1], body+b'x', body[:-1]+bytes([body[-1] ^ 64])):
                binding = hashlib.sha256(wire[:38]+hashlib.sha256(changed).digest()).digest()
                damaged.write_bytes(wire[:38]+binding+zstandard.ZstdCompressor(write_checksum=True).compress(changed))
                with self.assertRaises(ValueError):
                    storage.unpack(damaged, root / 'never')
                self.assertFalse((root / 'never').exists())


if __name__ == '__main__':
    unittest.main()
