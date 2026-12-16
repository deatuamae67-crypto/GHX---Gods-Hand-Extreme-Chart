"""Direct Python lookup after a verified GHXO admission."""
from dataclasses import FrozenInstanceError
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import explicit_ordinal_research as explicit
import ghx
import ghx_paged as paged
import ordinal_index_research as old
import strict_storage_research as storage
from tools.benchmark_strict_access import benchmark


class Lookup(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src, self.path = self.root/'src.json', self.root/'notes.ghxo'

    def source(self, groups):
        self.src.write_bytes(b'{"song":{"notes":['+
                             b','.join(b'{"sectionNotes":['+b','.join(notes)+b']}' for notes in groups)+b']}}')
        return [(s, note) for s, notes in enumerate(groups) for note in notes]

    def test_all_versions_sections_and_closed_readers(self):
        big = b'[355,1,0,"'+b'a'*10000+b'"]'
        one = b'[ 1.2300, 0 ,0]'
        expected = self.source([[one, one, big], [], [one, big]])
        base = self.root/'src.ghx'
        paged.pack(self.src, base, 'fast', 256, 16, False, len(expected), False, True, raw_notes=True)
        for version in (3, 4, 5, 6):
            explicit.build(base, self.path, version=version)
            with self.subTest(version=version), explicit.View(self.path) as reader:
                original = reader.audit()
                lookup = reader.snapshot(max_bytes=1 << 20)
                self.assertEqual(lookup.record_sha256, original['record_sha256'])
                self.assertEqual(lookup.total, original['explicit_ids'])
                self.assertEqual(lookup.uniform_rows, 0)
                size = lookup.storage_bytes
                self.assertEqual(size, reader.snapshot(size).storage_bytes)
                for invalid in (-1, 0, size-1, 1 << 64, True, 0.1, None):
                    with self.assertRaisesRegex(ValueError, 'byte budget'):
                        reader.snapshot(invalid)
                self.assertEqual(reader.record_at(0), expected[0])
            self.path.unlink()
            with patch('builtins.open', side_effect=AssertionError('unexpected file access')):
                self.assertEqual([lookup.at(i) for i in range(len(expected))], expected)
                for i in (-1, len(expected), 2**64, False, 2.0, None):
                    with self.assertRaises(IndexError):
                        lookup.at(i)
            data = lookup.at(2)[1]
            self.assertTrue(data.readonly)
            with self.assertRaises(TypeError):
                data[0] = 0
            with self.assertRaises(FrozenInstanceError):
                lookup.total = 0

    def test_empty_and_changed_source(self):
        self.source([[]])
        storage._json_candidate(self.src, self.path, 0, 0, 'standard', old.signature_path(self.src))
        with explicit.View(self.path, 0) as reader:
            snapshot = reader.snapshot(0)
            self.assertEqual(snapshot.storage_bytes, 0)
            with self.assertRaises(IndexError):
                snapshot.at(0)
            with self.path.open('ab') as changed:
                changed.write(b'\0')
            with self.assertRaises(ValueError):
                reader.snapshot(1000)

    def test_widths_pages_padding_and_partial_frame(self):
        # 12-bit IDs across a page boundary. Short final frame has a
        # different width and the last two identical notes remain distinct.
        keys = [b'[%d,0,0]' % i for i in range(4096)]
        entries = keys*16+keys[:127]+keys[:17]+[keys[16], keys[16]]
        expected = self.source([entries])
        storage._json_candidate(self.src, self.path, len(entries), 65536+127, 'columns-literal',
                                old.signature_path(self.src))
        with explicit.View(self.path) as reader:
            direct = reader.snapshot(4 << 20)
        self.assertEqual(direct.uniform_rows, 65536+127)
        self.assertEqual(direct.blocks, 2)
        for i, record in enumerate(expected):
            self.assertEqual(direct.at(i), record)
        for width in range(1, 12):
            with self.subTest(width=width):
                self.path.unlink()
                group = keys[:1 << width]+keys[:7 if width >= 3 else 1]
                records = self.source([group])
                storage._json_candidate(self.src, self.path, len(group), 0, 'standard', old.signature_path(self.src))
                with explicit.View(self.path) as reader:
                    self.assertEqual(reader.audit()['logical_id_bits'], width*len(group))
                    direct = reader.snapshot(4 << 20)
                self.assertEqual([direct.at(i) for i in range(len(group))], records)

    def test_maximum_frame_density_and_uneven_buckets(self):
        # Exercise 4,096 different frame starts in one bucket. Use a
        # verified small frame as input for the in-memory builder only.
        from explicit_lookup_research import build
        self.source([[b'[0,0,0]', b'[1,1,0]', b'[2,2,0]']])
        storage._json_candidate(self.src, self.path, 3, 2, 'columns-literal', old.signature_path(self.src))
        with explicit.View(self.path) as reader:
            double, single = (reader.reader.block_payload(i) for i in range(2))
        raw = [single]*4096+[double]+[single]*4094+[double, single]
        records = []
        for block in raw:
            if block[1] == 1:
                records.append((0, b'[2,2,0]'))
            else:
                records.extend(((0, b'[0,0,0]'), (0, b'[1,1,0]')))
        expected = hashlib.sha256(b''.join(ghx.RECORD.pack(s, len(note))+note for s, note in records))
        class Fixture:
            total, blocks = len(records), len(raw)
            version = 6
            def __init__(self):
                self.reader = self
            def block_payload(self, i):
                return raw[i]
            def _stable(self):
                pass
            def audit(self):
                return dict(logical_id_bits=self.total, packed_id_bytes=self.blocks,
                            dictionary_bytes=15*self.total, record_sha256=expected.hexdigest())
        fixture = Fixture()
        direct = build(fixture, 4 << 20)
        self.assertEqual(direct.uniform_rows, 0)
        self.assertEqual(len(direct._anchors), 3)
        for i, record in enumerate(records):
            self.assertEqual(direct.at(i), record)
        with self.assertRaisesRegex(ValueError, 'budget'):
            build(fixture, direct.storage_bytes-1)

    def test_compact_dictionary_layouts_and_exact_budgets(self):
        from explicit_lookup_research import _FRAME, _SHARED_SECTION, _FIXED_KEYS, _SHORT_OFFSETS
        a, b = b'[1,0,0]', b'[2,0,0]'
        longer = b'[3,0,0,"abc"]'
        large = b'[4,0,0,"'+b'x'*66000+b'"]'
        # Each fixture is one frame. Exercise every choice independently:
        # fixed stride, shared section, and short/long sentinel offsets.
        cases = [
            ([[a,a,b]], _SHARED_SECTION | _FIXED_KEYS, 8+len(a)+len(b)),
            ([[a],[b,b]], _FIXED_KEYS, 4+8+len(a)+len(b)),
            ([[a,longer,a]], _SHARED_SECTION | _SHORT_OFFSETS, 4+6+len(a)+len(longer)),
            ([[a],[longer,a]], _SHORT_OFFSETS, 8+12+2*len(a)+len(longer)),
            ([[a,large,a]], _SHARED_SECTION, 4+12+len(a)+len(large)),
            ([[a],[large]], 0, 12+8+len(a)+len(large)),
        ]
        for i, (groups, flags, dictionary) in enumerate(cases):
            with self.subTest(case=i):
                expected = self.source(groups)
                if self.path.exists():
                    self.path.unlink()
                storage._json_candidate(self.src, self.path, len(expected), 0, 'standard',
                                        old.signature_path(self.src))
                with explicit.View(self.path) as reader:
                    self.assertEqual(reader.blocks, 1)
                    info = reader.audit()
                    direct = reader.snapshot(1 << 20)
                    self.assertEqual(_FRAME.unpack_from(direct._frames)[2] & 112, flags)
                    size = _FRAME.size+8+dictionary+info['packed_id_bytes']
                    self.assertEqual(direct.storage_bytes, size)
                    self.assertLess(direct.storage_bytes,
                                    _FRAME.size+8+sum(8+4+len(k[1]) for k in set(expected))+
                                    info['packed_id_bytes'])
                    self.assertEqual(reader.snapshot(size).storage_bytes, size)
                    with self.assertRaisesRegex(ValueError, 'byte budget'):
                        reader.snapshot(size-1)
                self.assertEqual([direct.at(i) for i in range(len(expected))], expected)
                self.assertTrue(all(direct.at(i)[1].readonly for i in range(len(expected))))

    def test_transport_comparison(self):
        entries = [b'[%d,1,0]' % i for i in range(129)]
        self.source([entries, entries])
        path = self.root/'test.ghxs'
        result = storage.build(self.src, path, maximum=True, align_rows=43, packing='columns-literal')
        info = benchmark(path, max_notes=258, max_bytes=1 << 20, queries=250, check_all=True,
                         expected=result['record_sha256'])
        self.assertEqual(info['disk_comparisons'], 66)
        self.assertEqual(info['full_check']['explicit_occurrences'], 258)
        self.assertEqual(info['full_check']['framed_packed_id_sha256'],
                         result['occurrence_conformance']['framed_packed_id_sha256'])
        self.assertTrue(info['trusted_digest_matched'])
        with self.assertRaisesRegex(ValueError, 'query budget'):
            benchmark(path, max_notes=258, max_bytes=1 << 20, queries=0)


if __name__ == '__main__':
    unittest.main()
