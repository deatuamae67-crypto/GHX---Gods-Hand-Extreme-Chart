"""Both explicit walkers must process all slots, including long and equal keys."""
import hashlib
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import compact_explicit_directory_research as explicit
import explicit_id_profile_research as profile
import explicit_occurrence_conformance as occurrence
import ghx
import integrated_entropy_ordinal_research as integrated


class Verification(unittest.TestCase):
    @staticmethod
    def block(records):
        raw = b''.join(profile.REC.pack(s, len(n))+n for s, n in records)
        wire, _ = explicit.candidates(raw, (256,))[0]
        return (54, len(records), len(raw), hashlib.sha256(raw).digest(), wire)

    @staticmethod
    def prefix(blocks, sections):
        n = sum(b[1] for b in blocks)
        reader = SimpleNamespace(total=n, sections=sections, block_count=len(blocks), revision=4,
                                 indexed=False, block_payload=blocks.__getitem__)
        return integrated.verify_prefix(reader, n, explicit_only=True)

    def test_hashes_and_visits_on_both_sides_of_the_cache_limit(self):
        notes = [b'[1,0,0,"' + b'x'*(size-10) + b'"]' for size in (127, 128, 129, 301)]
        self.assertEqual(list(map(len, notes)), [127, 128, 129, 301])
        inputs = [(i//513, notes[(i*3) % 4]) for i in range(1027)]
        tag, count, size, digest, wire = self.block(inputs)
        view = explicit.View(wire, size)
        ordered = hashlib.sha256()
        seen = []
        self.assertEqual(view.verify(digest, visitor=lambda s, n: seen.append((s, n)), ordered=ordered), digest)
        self.assertEqual(ordered.digest(), digest)
        self.assertEqual(seen, inputs)
        self.assertEqual([view.record_at(i) for i in range(count)], inputs)
        scan = occurrence.OccurrenceScan([(tag, count, size, digest, wire)], count, count)
        self.assertEqual(list(scan), inputs)
        self.assertEqual(scan.finish()['record_sha256'], digest.hex())

    def test_section_checks_are_per_slot_and_local_to_the_reader(self):
        note = b'[12,0,0]'
        items = [(0, note)] * 300 + [(1, note)] * 300
        block = self.block(items)
        sections = [{'sectionNotes': []}, {'sectionNotes': []}]
        with patch.object(ghx, 'validate_note', wraps=ghx.validate_note) as validate:
            first = self.prefix([block], sections)
            self.assertEqual(first['actual_notes'], 600)
            self.assertEqual(first['record_sha256'], block[3].hex())
            self.assertEqual(validate.call_count, 1)
            self.prefix([block], sections)
            self.assertEqual(validate.call_count, 2)
        with self.assertRaisesRegex(ValueError, 'invalid explicit record'):
            self.prefix([block], [sections[0], {}])
        with self.assertRaisesRegex(ValueError, 'record order'):
            self.prefix([block, self.block([(0, note)])], sections)
        with self.assertRaises(ValueError):
            self.prefix([block, self.block([(1, b'[12,"a",0]')])], sections)

    def test_all_direct_bit_windows(self):
        # Use a single little-endian integer as an independent packing oracle.
        for width in range(1, 13):
            values = [(i*97+11) % (1 << width) for i in range(111)]
            joined = sum(v << (width*i) for i, v in enumerate(values))
            data = joined.to_bytes((len(values)*width+7)//8, 'little')
            self.assertEqual([profile.id_at(data, i, width) for i in range(len(values))], values)

    def test_unmatched_and_corrupt_long_notes(self):
        values = [(0, b'[0,1,0,"' + b'w'*400 + b'"]')] * 520
        block = self.block(values)
        scan = occurrence.OccurrenceScan([block], 520, 520)
        with self.assertRaisesRegex(ValueError, 'mismatch'):
            occurrence.compare_records(scan, values[:-1] + [(0, b'[1,2,0]')])
        self.assertIsNone(scan.report)
        with self.assertRaisesRegex(ValueError, 'digest'):
            self.prefix([(*block[:3], bytes(32), block[4])], [{'sectionNotes': []}])


if __name__ == '__main__':
    unittest.main()
