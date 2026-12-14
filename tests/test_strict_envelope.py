"""GHXS v10 restores the exact v8/v9 frames, including every individual ID."""
import hashlib
import io
from pathlib import Path
import tempfile
import unittest

import audit_explicit_ordinal as audit
import compact_global_ordinal_research as compact
import strict_envelope_research as envelope
import strict_metadata_research as metadata
import strict_storage_research as storage


class Envelope(unittest.TestCase):
    def test_syntax_precedence_and_escaped_utf8(self):
        src = b'{"song":{"notes":[{"mustHitSection":true,"sectionNotes":[]}]}}'
        encoded = envelope.encode(metadata.encode(src))
        self.assertEqual(encoded, bytes((128, 2, 91, 129, 133, 125, 137)))
        self.assertEqual(metadata.decode(envelope.decode(encoded, len(src)), len(src)), src)
        self.assertEqual(len(envelope._SYNTAX), len(set(envelope._SYNTAX)))
        for lexeme in envelope._SYNTAX:
            self.assertEqual(envelope.decode(envelope.encode(lexeme), len(lexeme)), lexeme)
        for src in (bytes(range(1, 256)), '雪 em São Tomé'.encode(), b'\x80\xff', b'\x01"{}"'):
            wire = envelope.encode(src)
            self.assertEqual(envelope.decode(wire, len(src)), src)
            with self.assertRaises(ValueError):
                envelope.decode(wire, len(src)-1)
        for bad in (b'', b'\x00', b'\x00 ', b'\xff', b'{\x01{', b',\x04true', b'\x80\x00'):
            with self.subTest(wire=bad), self.assertRaises(ValueError):
                envelope.decode(bad, 1024)
        with self.assertRaises(ValueError):
            envelope.encode(b'\x00')

    def test_literal_and_compressed_components(self):
        # The transformed dictionary and ID payload are opaque here.
        for mode in (0, 1, 128, 134):
            for keys, rows in ((1, 1), (1, 256), (3, 257), (4096, 4096), (4096, 65537)):
                for step, stride in enumerate((256, 1024, 4096, 16384, 65536)):
                    width = max(1, (keys-1).bit_length())
                    literal = (rows+stride-1)//stride + (rows*width+7)//8
                    for sn in (literal, max(2, literal-1)):
                        dr, raw = 15*keys, 15*rows
                        dn = dr-1 if mode else dr
                        rest = b'xyz'+bytes(sn)
                        numbers = lambda *fields: b''.join(map(compact.varint, fields))
                        frame = (b'8'+numbers(rows, raw)+b'GHE6'+bytes((mode, step))+
                                 numbers(keys, rows, dr, dn, sn)+rest)
                        with self.subTest(mode=mode, keys=keys, stride=stride, sn=sn):
                            small = envelope.shrink(frame)
                            self.assertLess(len(small), len(frame))
                            self.assertTrue(small.endswith(rest))
                            self.assertEqual(envelope.expand(small), frame)
        for tag in (54, 55):
            frame = bytes((tag,))+b'legacy'
            self.assertEqual(envelope.expand(envelope.shrink(frame)), frame)

    def test_reject_ambiguous_or_unbounded_fields(self):
        for frame in (b'', b'\x1c', b'\x15', b'\xff', b'\x40', b'\x1c\x81\0\x0fabc',
                      b'\x1c\x01\x08abc', b'\x1c\x01\x0fab', b'\x1c\xff\xff\xff\xff\x1fabc',
                      b'\x14\x01\x0f\x01\x0fabc', b'\x0c\x01\x0f\x02abc',
                      b'\x3c\x01\x0f\x00\x0fabc', b'\x3c\x01\x0f\x80\x10abc'):
            with self.subTest(frame=frame), self.assertRaises(ValueError):
                envelope.expand(frame)


class Transport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import zstandard as zstd
        cls.compress = staticmethod(zstd.ZstdCompressor(write_checksum=True).compress)
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        cls.src, cls.path = cls.root/'chart.json', cls.root/'chart.ghxs'
        notes = [b'[%d.%04d,%d,0]' % (258-i, i, i%13) for i in range(258)]
        notes += [b'[1,1,1]', b'[1,1,1]', b'[1,1,1]', b'[ 4.0,12,100]']
        cls.src.write_bytes(b'{"song":{"song":"\xe2\x98\x82","bpm":135,"notes":[{"sectionNotes":['+
                            b','.join(notes)+b']}]}}')
        cls.count = len(notes)
        cls.info = storage.build(cls.src, cls.path, cls.count, maximum=True,
                                 align_rows=109, packing='columns-literal')

    @staticmethod
    def projection(view, fmt, ranked):
        raw, tokens, body, original = [io.BytesIO() for _ in range(4)]
        storage._project(view.reader, raw, fmt, ranked, tokens=False)
        storage._project(view.reader, original, fmt, ranked, tokens=True)
        storage._refine(raw, tokens, slim=False)
        if tokens.getvalue() != original.getvalue():
            raise AssertionError('cached projection changed')
        storage._refine(tokens, body, slim=True)
        flags = (compact.STRIDES.index(view.stride) | (4*ranked) | (8*(fmt in storage._LAYERED)) |
                 (16*(fmt >= 7)) | (32*(fmt >= storage._PAIRED)))
        return flags, body.getvalue()

    def bound(self, flags, body, wire=None):
        prefix = b'GHXS\x0a'+bytes((flags,))
        if wire is None:
            wire = self.compress(body)
        return prefix+hashlib.sha256(prefix+hashlib.sha256(body).digest()).digest()+wire

    def test_maximum_preserves_earlier_winners(self):
        costs = self.info['trials']
        self.assertIn(10, [t['ghxs_version'] for t in costs])
        self.assertEqual(self.info['stored_bytes'], min(t['stored_bytes'] for t in costs))
        self.assertLessEqual(self.info['stored_bytes'],
                             min(t['stored_bytes'] for t in costs if t['ghxs_version'] < 10))

    def test_all_filters_and_outer_codecs(self):
        seen = set()
        with storage.open_view(self.path, self.count) as base:
            expected = audit.check_occurrences(base, self.src, raw_notes=True)
            for fmt in (4, 5, 7, storage._LAYERED_DECIMAL, storage._PAIRED, storage._LAYERED_PAIRED):
                for ranked in (False, True):
                    flags, body = self.projection(base, fmt, ranked)
                    raw = self.compress(body) if flags & 8 else body
                    wires = dict(metadata.alternatives(raw, extreme=True))
                    wires[0] = self.compress(raw)
                    for mode, wire in wires.items():
                        seen.add(mode)
                        path = self.root/'replay.ghxs'
                        path.write_bytes(self.bound(flags|(mode << 5), body, wire))
                        with self.subTest(fmt=fmt, ranked=ranked, mode=mode), \
                                storage.open_view(path, self.count) as view:
                            self.assertEqual(audit.check_occurrences(view, self.src, raw_notes=True), expected)
                            for i in range(base.blocks):
                                self.assertEqual(view.reader.block_payload(i), base.reader.block_payload(i))
        self.assertTrue({0, 2, 4} <= seen)

    def test_rebound_projection_fails_closed(self):
        bad, dest = self.root/'bad.ghxs', self.root/'bad.ghxo'
        with storage.open_view(self.path, self.count) as base:
            flags, body = self.projection(base, storage._PAIRED, False)
        stream = io.BytesIO(body)
        length = compact.read_var(stream.read)
        start = stream.tell()
        stream.seek(length, 1)
        for expected in (self.count, 3):
            self.assertEqual(compact.read_var(stream.read), expected)
        first = stream.tell()
        n = compact.read_var(stream.read)
        frame = stream.tell()
        stream.seek(n, 1)
        n = compact.read_var(stream.read)
        stream.seek(n, 1)
        final = stream.tell()
        cases = [(flags & ~16, body), (flags | 3, body), (flags, body[:-1]), (flags, body+b'x'),
                 (flags, body[:first]+b'\0'+body[first:]), (flags, body[:final]+
                  compact.varint(len(body)-final)+body[final:])]
        for offset in (start, frame, final):
            for value in (0xff, 0x40, 0x00):
                cases.append((flags, body[:offset]+bytes((value,))+body[offset+1:]))
        for i, (control, data) in enumerate(cases):
            bad.write_bytes(self.bound(control, data))
            with self.subTest(case=i), self.assertRaises(ValueError):
                storage.unpack(bad, dest, self.count)
            self.assertFalse(dest.exists())
        bad.write_bytes(self.bound(flags, body))
        with self.assertRaises(ValueError):
            storage.unpack(bad, dest, self.count-1)
        with self.assertRaises(ValueError):
            storage.unpack(bad, dest, self.count, max_archive_bytes=189)
        self.assertFalse(dest.exists())


if __name__ == '__main__':
    unittest.main()
