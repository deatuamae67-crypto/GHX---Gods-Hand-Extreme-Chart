"""GHXS v9 dictionary fields stay reversible independently of the ID stream."""
import hashlib
import io
from pathlib import Path
import tempfile
import unittest

import audit_explicit_ordinal as audit
from compact_explicit_dictionary_research import varint
import compact_global_ordinal_research as compact
import ghx
import strict_columns_research as columns
import strict_decimal_research as decimal
import strict_metadata_research as metadata
import strict_storage_research as storage


def literal(entries):
    return b''.join(ghx.RECORD.pack(4+len(note), section)+note for section, note in entries)


def numbers(*values):
    return b''.join(map(varint, values))


class PairedFields(unittest.TestCase):
    def test_exact_wire_and_noncanonical_escapes(self):
        raw = literal([(0, b'[0,0,0]'), (0, b'[0,7,0]'), (0, b'[1,8,2]'),
                       (2, b'[1.0,999999999,2]'), (2, b'[1.0,0,0]')])
        prefix = numbers(15000, 0, 0, 0, 2, 2, 1, 1, 3, 1, 1)
        lanes = numbers(0, 7, 32769, 8, 32769, 999999999, 0)
        refs = numbers(0, 0, 0, 1, 1)
        table = numbers(0, 0, 1, 0)
        suffixes = b'\x020]\x022]'
        expected = prefix + lanes + refs + table + suffixes
        self.assertEqual(decimal.forward(raw, 5, 15000, paired=True), expected)
        self.assertEqual(decimal.inverse(expected, 5, len(raw), paired=True), raw)
        for invalid in (
            prefix+numbers(32768, 0)+lanes[1:]+refs+table+suffixes,
            prefix+numbers(32773, 9)+lanes[1:]+refs+table+suffixes,
            prefix+numbers(32768, 1000000000)+lanes[1:]+refs+table+suffixes,
            prefix+numbers(8)+lanes[1:]+refs+table+suffixes,
            prefix+lanes+numbers(1)+refs[1:]+table+suffixes,
            prefix+lanes+refs+numbers(0, 0, 15, 0)+suffixes,
            prefix+lanes+refs+numbers(0, 0, 1, 1 << 31)+suffixes,
            prefix+lanes+refs+numbers(0, 0, 0, 0)+suffixes,
            expected+b'x', expected[:-1], expected[:len(prefix)+4],
        ):
            with self.subTest(data=invalid), self.assertRaises(ValueError):
                decimal.inverse(invalid, 5, len(raw), paired=True)

    def test_pair_table_is_canonical(self):
        raw = literal([(0, b'[0,0,0]'), (0, b'[0,1,0]')])
        bad = numbers(15000, 0, 0, 1, 1, 0, 1, 0, 1, 0, 0, 0, 0) + b'\x020]'
        with self.assertRaisesRegex(ValueError, 'noncanonical'):
            decimal.inverse(bad, 2, len(raw), paired=True)

    def test_maximum_distinct_suffixes_and_lanes(self):
        entries = [(i, b'[%d,%d,%d]' % (i, 999999999 if i & 1 else 7, i)) for i in range(4096)]
        raw = literal(entries)
        wire = decimal.forward(raw, len(entries), paired=True)
        self.assertEqual(decimal.inverse(wire, len(entries), len(raw), paired=True), raw)
        with self.assertRaisesRegex(ValueError, 'decimal fields'):
            columns.transform(b'', paired=True)


class PairedTransport(unittest.TestCase):
    def test_layering_ranking_and_outer_codecs(self):
        import zstandard as zstd
        compress = zstd.ZstdCompressor(write_checksum=True).compress
        # Include descending times, literal fallback, whitespace, two
        # identical heads, a partial block and a lane above the escape.
        notes = [b'[%d.%04d,%d,0]' % (257-i, i, i%19) for i in range(257)]
        notes += [b'[-1,0,0]', b'[ 1.00 , 10 ,0]', b'[ 1.00 , 10 ,0]']
        with tempfile.TemporaryDirectory() as tmp:
            src, archive, candidate, out = (Path(tmp)/s for s in
                                            ('src.json', 'test.ghxs', 'derived.ghxs', 'forbidden.ghxo'))
            src.write_bytes(b'{"song":{"notes":[{"sectionNotes":['+b','.join(notes)+b']}]}}')
            info = storage.build(src, archive, align_rows=109, packing='columns-literal', maximum=True)
            self.assertEqual(info['stored_bytes'], min(t['stored_bytes'] for t in info['trials']))
            with storage.open_view(archive) as base:
                reference = audit.check_occurrences(base, src, raw_notes=True)
                for layered in (False, True):
                    for ranked in (False, True):
                        flags = compact.STRIDES.index(base.stride) | 16 | (8*layered) | (4*ranked)
                        stream = io.BytesIO()
                        version = storage._LAYERED_PAIRED if layered else storage._PAIRED
                        storage._project(base.reader, stream, version, ranked, tokens=True)
                        body = stream.getvalue()
                        raw = compress(body) if layered else body

                        def bound(bits, payload):
                            control = b'GHXS\x09'+bytes([bits])
                            return control+hashlib.sha256(control+hashlib.sha256(body).digest()).digest()+payload

                        wires = dict(metadata.alternatives(raw, extreme=True))
                        wires[0] = compress(raw)
                        if not layered:  # an inner Zstd frame may already be incompressible
                            self.assertTrue({0, 2, 4} <= set(wires))
                        for mode, payload in wires.items():
                            with self.subTest(layered=layered, ranked=ranked, mode=mode):
                                candidate.write_bytes(bound(flags | (mode << 5), payload))
                                with storage.open_view(candidate) as view:
                                    self.assertEqual(reference, audit.check_occurrences(view, src, raw_notes=True))
                                    self.assertTrue(all(view.reader.block_payload(i) == base.reader.block_payload(i)
                                                        for i in range(base.blocks)))
                        for invalid in (flags & ~16, flags | 3, flags | 32, flags ^ 8):
                            candidate.write_bytes(bound(invalid, wires[0]))
                            with self.assertRaises(ValueError):
                                storage.unpack(candidate, out)
                            self.assertFalse(out.exists())


if __name__ == '__main__':
    unittest.main()
