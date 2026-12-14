"""Direct JSON and bounded compression retain the canonical GHXO bytes."""
import hashlib
import io
from pathlib import Path
import random
import tempfile
import unittest
from unittest.mock import patch

import compact_explicit_header_research as header
import explicit_ordinal_research as explicit
import ghx
import ghx_paged as paged
import ordinal_index_research as old
import strict_storage_research as storage
import validate_paged


class DirectBuilder(unittest.TestCase):
    def compare(self, entries, rows, packings):
        with tempfile.TemporaryDirectory() as tmp:
            src, via, direct, ghxo = (Path(tmp)/name for name in
                                     ('test.json', 'via.ghx', 'direct.ghxo', 'reference.ghxo'))
            src.write_bytes(b'{"song":{"song":"Las Luces","bpm":130,"notes":['+
                            b','.join(b'{"sectionNotes":['+b',\n'.join(group)+b']}' for group in entries)+b']}}')
            expected = hashlib.sha256()
            count = 0
            for section, notes in enumerate(entries):
                for note in notes:
                    count += 1
                    expected.update(ghx.RECORD.pack(section, len(note))+note)
            paged.pack(src, via, 'fast', 4 << 20, 16, False, count, False, True,
                       reuse_identical_blocks=False, raw_notes=True)
            for mode in packings:
                with self.subTest(packing=mode, rows=rows):
                    report = storage._json_candidate(src, direct, count, rows, mode, old.signature_path(src))
                    reference = explicit.build(via, ghxo, version=6, max_notes=count, align_rows=rows,
                                               merge_source_blocks=bool(rows), packing=mode,
                                               raw_target=7 << 20 if rows else explicit.RAW_TARGET)
                    self.assertEqual(report['notes'], count)
                    self.assertEqual(report['record_sha256'], expected.hexdigest())
                    self.assertEqual(report['logical_id_bits'], reference['logical_id_bits'])
                    self.assertTrue(direct.read_bytes() == ghxo.read_bytes())
                    direct.unlink()
                    ghxo.unlink()

    def test_exact_record_spelling_and_equal_positions(self):
        same = b'[\r\n 1.0e2,1, 0, "caf\xc3\xa9"]'
        groups = [[same, same, b'[1.23450,2,0]'], [], [same, b'[1.23450,2,0]', same]]
        for rows in (0, 3, 5):
            self.compare(groups, rows, header.PACKING)
        self.compare([[]], 0, ['standard'])

    def test_vocabulary_does_not_shift_alignment(self):
        unique = [b'[%d,0,0]' % i for i in range(4099)]
        for rows in (0, 4098, 8200):
            self.compare([unique[:4096]+[unique[0]]+unique[4096:]+unique], rows,
                         ['columns-literal', 'front'])

    def test_byte_window_does_not_shift_alignment(self):
        # The same huge note fits an integer number of times in neither
        # window. Include a residual short note at both ends.
        big = b'[2,1,0,"'+b'a'*900000+b'"]'
        notes = [b'[1,0,0]']+[big]*10+[b'[3,2,0]']
        for rows in (0, 10):
            self.compare([notes], rows, ['literal'])

    def test_bypass_intermediate_but_verify_each_slot(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp)/'input.json'
            path = Path(tmp)/'file.ghxs'
            src.write_bytes(b'{"song":{"notes":[{"sectionNotes":[[1,2,0],[1,2,0]]}]}}')
            with patch.object(paged, 'pack', side_effect=AssertionError('unexpected conversion')):
                info = storage.build(src, path, 2, wr_list=True, maximum=True)
            self.assertTrue(info['direct_json'])
            self.assertEqual(info['intermediate_bytes'], 0)
            self.assertEqual(info['occurrence_conformance']['source_occurrences_compared'], 2)
            self.assertEqual(info['wr_list']['total_individual_notes'], 2)
            path.unlink()
            old_signature = old.signature_path(src)
            src.write_bytes(src.read_bytes()+b'\n')
            with self.assertRaises(ValueError):
                storage._json_candidate(src, path, 2, 0, 'standard', old_signature)
            path.unlink(missing_ok=True)
            with self.assertRaises(ValueError):
                storage.build(src, path, 1, wr_list=True, maximum=True)
            self.assertFalse(path.exists())


class PagedBuilder(unittest.TestCase):
    def test_strict_ingestion_matches_full_build(self):
        same = b'[0.100,1,1.250]'
        group = [same, b'[1e-1,2,-1]', b'[0.1,2,1.25]']*51
        with tempfile.TemporaryDirectory() as tmp:
            src, base, out, ref = (Path(tmp)/name for name in ('src.json', 'base.ghx', 'out', 'ref'))
            src.write_bytes(b'{"song":{"notes":[{"sectionNotes":['+b','.join(group)+
                            b']},{"sectionNotes":['+b','.join(group)+b']}]}}')
            count = 2*len(group)
            for indexed in (False, True):
                for compact in (False, True):
                    paged.pack(src, base, 'fast', 230, 7, indexed, count, False, compact, raw_notes=True)
                    expected = validate_paged.validate(base, count, reuse_decoded_blocks=False)
                    with patch.object(validate_paged, 'load_json', wraps=validate_paged.load_json) as parse:
                        cached = validate_paged.validate(base, count, reuse_decoded_blocks=False,
                                                         cache_note_checks=True)
                        self.assertLess(parse.call_count, count)
                    self.assertEqual(expected, cached)
                    for rows in (0, 101):
                        mode = 'columns-literal' if compact else 'front'
                        with self.subTest(indexed=indexed, compact=compact, rows=rows):
                            result = storage._candidate(base, out, count, rows, mode, old.signature_path(base))
                            explicit.build(base, ref, max_notes=count, version=6, align_rows=rows,
                                           merge_source_blocks=bool(rows), packing=mode,
                                           raw_target=7 << 20 if rows else explicit.RAW_TARGET)
                            self.assertEqual(result['record_sha256'], expected['record_sha256'])
                            self.assertTrue(out.read_bytes() == ref.read_bytes())
                            out.unlink()
                            ref.unlink()
                    base.unlink()

    def test_corrupted_source_fails_before_publication(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, base, out = (Path(tmp)/name for name in ('src.json', 'base.ghx', 'out.ghxs'))
            src.write_bytes(b'{"song":{"notes":[{"sectionNotes":[[1,2,0],[1,2,0]]}]}}')
            paged.pack(src, base, 'fast', 256, 16, True, 2, False, True, raw_notes=True)
            data = bytearray(base.read_bytes())
            data[18] ^= 1
            base.write_bytes(data)
            with self.assertRaises(ValueError):
                storage.build(base, out, 2, wr_list=True, source_chart=src, maximum=True)
            self.assertFalse(out.exists())


class BoundedTrials(unittest.TestCase):
    def test_limit_counts_header_and_exact_ties(self):
        import zstandard as zstd
        rng = random.Random(9843)
        for data in (b'a'*129, b'b'*(1 << 20), rng.randbytes((1 << 20)+11)):
            ref = io.BytesIO()
            storage._write_frame(io.BytesIO(data), ref, len(data), 3)
            limit = 38+len(ref.getvalue())
            for delta in (-1, 0, 1):
                out = io.BytesIO()
                out.write(bytes(38))
                result = storage._bounded_frame(io.BytesIO(data), out, len(data), 3, limit+delta)
                self.assertEqual(result, delta >= 0)
                self.assertLessEqual(out.tell(), limit+delta)
                if result:
                    self.assertTrue(out.getvalue()[38:] == ref.getvalue())
                    self.assertTrue(zstd.ZstdDecompressor().decompress(out.getvalue()[38:]) == data)

    def test_reject_incomplete_source(self):
        with self.assertRaises((ValueError, EOFError)):
            storage._bounded_frame(io.BytesIO(b'123'), io.BytesIO(), 10, 3, 100)


if __name__ == '__main__':
    unittest.main()
