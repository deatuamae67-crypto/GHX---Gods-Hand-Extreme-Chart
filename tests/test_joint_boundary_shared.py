"""Parity of the direct GHE6 writer and multi-budget partition search."""
import hashlib
import unittest
from unittest.mock import patch

import joint_boundary_page_research as j
from explicit_block_partition_benchmark import fixture
from vocabulary_boundary_benchmark import shifted


class SharedSearch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            j.codecs.zstd()
            j.codecs.brotli()
        except RuntimeError as exc:
            raise unittest.SkipTest(str(exc))

    def test_direct_bytes_match_all_intermediate_formats(self):
        for size in (1, 257, 1025, 4095, 4096, 4097, 16385, 65537):
            with self.subTest(size=size):
                kind = 'unique' if size <= 4096 else 'uniform'
                raw = b''.join(fixture(kind, size))
                strides = (256, 4096, 65536) if size < 5000 else (16384, 65536)
                actual = j.v.h.direct_candidates(raw, strides)
                self.assertEqual(actual, j.v.h.candidates(raw, strides))
                for wire, meta in actual:
                    self.assertEqual(meta['explicit_ids'], size)
                    self.assertEqual(meta['logical_id_bits'], size * meta['bits_per_id'])
                    self.assertEqual(j.v.h.decode(wire, len(raw)), raw)

    def test_all_widths_and_partial_byte(self):
        for width in range(1, 13):
            nkeys = (1 << (width-1)) + 1
            rows = nkeys + 257
            records = []
            for i in range(rows):
                note = b'[%d,1,0]' % (i % nkeys)
                records.append(j.v.p.REC.pack(0, len(note)) + note)
            raw = b''.join(records)
            with self.subTest(width=width):
                direct = j.v.h.direct_candidates(raw, (256, 1024))
                self.assertEqual(direct, j.v.h.candidates(raw, (256, 1024)))
                self.assertEqual(direct[0][1]['bits_per_id'], width)

    def test_caps_share_costs_and_only_identical_winners(self):
        caps = (384, 4096, 98304)
        for records in (fixture('identical', 5003), fixture('uniform', 5003), shifted(6000)):
            raw = b''.join(records)
            n = sum(1 for _ in self.records(raw))
            expected = {c: j.choose(raw, n, max_page_bytes=c, cache_bytes=0) for c in caps}
            seen = []
            direct = j.v.h.direct_candidates

            def traced(part, strides, **kw):
                seen.append(len(strides))
                return direct(part, strides, **kw)

            with patch.object(j.v.h, 'direct_candidates', traced):
                results, work = j.choose_many(raw, n, iter((*caps, 384)))
            self.assertEqual(results, expected)
            self.assertEqual(sum(seen), work['encoded_candidates'] + work['selected_reencodes'])
            self.assertLess(work['encoded_candidates'], work['independent_candidates'])
            self.assertLessEqual(work['selected_reencodes'], work['independent_reencodes'])
            self.assertEqual(work['independent_candidates'],
                             sum(r['encoded_candidates'] for _, r in expected.values()))
            for cap, (blocks, report) in results.items():
                self.assertLessEqual(report['max_page_bytes'], cap)
                self.assertLessEqual(report['framed_bytes'], report['fixed_bytes'])
                decoded = b''.join(j.v.h.decode(b.wire, len(b.raw)) for b in blocks)
                self.assertEqual(decoded, raw)
                self.assertEqual(sum(b.rows for b in blocks), n)

    @staticmethod
    def records(raw):
        pos = 0
        while pos < len(raw):
            section, length = j.v.p.REC.unpack_from(raw, pos)
            yield section, raw[pos+8:pos+8+length]
            pos += 8 + length

    def test_identical_notes_still_have_individual_ids(self):
        raw = b''.join(fixture('identical', 5003))
        results, work = j.choose_many(raw, 5003, [98304, 4096])
        self.assertEqual(work['selected_reencodes'], 1)
        for (block,), report in results.values():
            view = j.v.h.View(block.wire, len(raw))
            visited = []
            view.verify(hashlib.sha256(raw).digest(), visitor=lambda s, n: visited.append((s, n)))
            self.assertEqual(visited, list(self.records(raw)))
            self.assertEqual(view.width, 1)
            self.assertEqual(view.audit()['logical_id_bits'], 5003)
            self.assertEqual(view.audit()['packed_id_bytes'], 626)
            self.assertEqual(view.record_at(5002), visited[5002])
            with self.assertRaises(IndexError):
                view.record_at(5003)

    def test_literal_page_and_dictionary_storage_options(self):
        for kind in ('identical', 'uniform', 'unique'):
            raw = b''.join(fixture(kind, 1025))
            baseline = j.v.h.direct_candidates(raw, (256, 4096))
            for packing in j.v.h.PACKING:
                trials = j.v.h.direct_candidates(raw, (256, 4096), packing=packing)
                for (wire, _), (reference, _) in zip(trials, baseline, strict=True):
                    with self.subTest(packing=packing, kind=kind):
                        view = j.v.h.View(wire, len(raw))
                        old = j.v.h.View(reference, len(raw))
                        self.assertEqual(view.keys, old.keys)
                        self.assertEqual(view.width, old.width)
                        self.assertEqual(view.rows, old.rows)
                        self.assertEqual(j.v.h.decode(wire, len(raw)), raw)
                        for i in range(view.pages):
                            self.assertEqual(view.page(i), old.page(i))
                            if 'literal' in packing:
                                self.assertEqual(view.data[view.offset(i)], 0)
                        if packing.startswith('front'):
                            self.assertEqual(wire[4], 128)
        with self.assertRaises(ValueError):
            j.v.h.direct_candidates(raw, packing='unsupported')

    def test_bad_caps_and_missing_candidates(self):
        raw = b''.join(fixture('uniform', 257))
        for caps in ([], (383,), (98305,), (4096, 4096.0), (True,), ('4096',)):
            with self.assertRaises(ValueError):
                j.choose_many(raw, 257, caps)
        for kwargs in (dict(budget=0), dict(cache_bytes=-1), dict(compression_search='unknown')):
            with self.assertRaises(ValueError):
                j.choose_many(raw, 257, (4096,), **kwargs)
        with patch.object(j.v.h, 'direct_candidates', return_value=[]):
            with self.assertRaisesRegex(ValueError, 'candidate missing'):
                j.choose_many(raw, 257, (4096,))
        for strides in ((), (256, 256), (512,), (4096.0,)):
            with self.assertRaises(ValueError):
                j.v.h.direct_candidates(raw, strides)
        with self.assertRaises(ValueError):
            j.v.h.direct_candidates(raw[:-1])


if __name__ == '__main__':
    unittest.main()
