"""Reduced encoder search retains the full strict replay and source proof."""
import hashlib
import io
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import compact_global_ordinal_research as compact
import ghx
import strict_storage_research as storage


class FastProfile(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src, self.path = self.root/'source.json', self.root/'fast.ghxs'
        notes = [b'[%d.%06d,%d,0]' % (i, i, i%8) for i in range(1537)]
        self.src.write_bytes(b'{"song":{"notes":[{"sectionNotes":['+b','.join(notes)+b']}]}}')
        self.notes = notes

    def test_build_replay_and_original(self):
        d = hashlib.sha256()
        for note in self.notes:
            d.update(ghx.RECORD.pack(0, len(note))+note)
        fast = storage.build(self.src, self.path, len(self.notes), fast=True,
                             expected=d.hexdigest(), wr_list=True)
        self.assertTrue(fast['fast'])
        self.assertTrue(fast['compact_properties'])
        self.assertEqual(fast['ghxs_version'], 10)
        self.assertEqual(fast['stored_bytes'], min(t['stored_bytes'] for t in fast['trials']))
        self.assertEqual(fast['record_sha256'], d.hexdigest())
        self.assertEqual(fast['occurrence_conformance']['source_occurrences_compared'], len(self.notes))
        self.assertEqual(fast['wr_list']['total_individual_notes'], len(self.notes))
        with storage.open_view(self.path, len(self.notes)) as view:
            direct = view.snapshot(4 << 20)
        for i, note in enumerate(self.notes):
            self.assertEqual(direct.at(i), (0, note))

    def test_maximum_includes_fast_candidates(self):
        # The integer predictor used to win the first comparison on
        # tiny inputs, preventing the shorter paired envelope from running.
        for n, note in enumerate((b'[  37,  5,2E+03, true]', b'[\r\n\t2E+03,3,3.0e00, null]')):
            self.src.write_bytes(b'{"song":{"song":"In\xc3\xadcio","keyCount":8,"bpm":176,"notes":['
                                 b'{"mustHitSection":true,"sectionNotes":[]},'
                                 b'{"mustHitSection":false,"sectionNotes":[]},'
                                 b'{"mustHitSection":true,"sectionNotes":['+note+b']}]}}')
            for packing in ('columns', 'columns-literal', 'front'):
                with self.subTest(case=n, packing=packing):
                    opts = dict(align_rows=19, packing=packing, wr_list=True)
                    quick = storage.build(self.src, self.path, 1, fast=True, **opts)
                    path = self.root/'result.ghxs'
                    best = storage.build(self.src, path, 1, maximum=True, **opts)
                    self.assertLessEqual(best['stored_bytes'], quick['stored_bytes'])
                    self.assertEqual(best['occurrence_conformance'], quick['occurrence_conformance'])
                    self.assertTrue(any(t['ghxs_version'] == 1 and t['level'] == 3 for t in best['trials']))
                    self.path.unlink()
                    path.unlink()

    def test_layered_fallback_and_cli(self):
        args = [sys.executable, storage.__file__, 'build', str(self.src), str(self.path),
                '--wr-list', '--fast', '--align-rows', '123']
        result = subprocess.run(args, text=True, capture_output=True, check=True, timeout=90)
        report = json.loads(result.stdout)
        self.assertTrue(report['fast'])
        self.assertIn('inner_bytes', report)
        self.path.unlink()
        with patch.object(storage, '_inner_frame', return_value=False):
            fallback = storage.build(self.src, self.path, fast=True, align_rows=123, wr_list=True)
        self.assertNotIn('inner_bytes', fallback)
        self.assertEqual(fallback['record_sha256'], report['record_sha256'])
        self.assertEqual(fallback['occurrence_conformance'], report['occurrence_conformance'])
        self.path.unlink()
        for extra in (['--maximum'], ['--format', 'zstd'], ['--decimal-columns']):
            result = subprocess.run(args+extra, text=True, capture_output=True, timeout=60)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(self.path.exists())

    def test_failures_do_not_install(self):
        for options in (dict(fast=True, maximum=True), dict(fast=True, ghxs=False),
                        dict(fast=1), dict(fast=True, expected='0'*64)):
            with self.assertRaises(ValueError):
                storage.build(self.src, self.path, **options)
            self.assertFalse(self.path.exists())
        self.src.write_bytes(b'{"song":{"notes":[{"sectionNotes":[[1,2,0]]}],"events":[[1,[["Combo","1",""]]]]}}')
        with self.assertRaises(ValueError):
            storage.build(self.src, self.path, fast=True, wr_list=True)
        self.assertFalse(self.path.exists())


class AlignedCompression(unittest.TestCase):
    @staticmethod
    def projection(frames):
        return (b'\x02{}'+compact.varint(len(frames))*2+
                b''.join(compact.varint(len(f))+f for f in frames[:-1])+(frames[-1] if frames else b''))

    def test_single_standard_frame_oversize_blocks_and_tail(self):
        import zstandard as zstd
        rng = random.Random(7731)
        for frames in ([], [b'one'], [b'a'*24901]*29+[b'b'*14],
                       [rng.randbytes(n) for n in (257, 65536, 1, 150001, 45000, 127000, 131072, 331)]):
            body = self.projection(frames)
            for level in (19, 22):
                for target in (65536, 131072):
                    out = io.BytesIO()
                    self.assertTrue(storage._aligned_inner(io.BytesIO(body), out, len(body), level, target))
                    data = out.getvalue()
                    self.assertEqual(zstd.ZstdDecompressor().decompress(data), body)
                    restored = io.BytesIO()
                    self.assertEqual(storage._read_frame(io.BytesIO(data), restored, len(body), minimum=4),
                                     (len(body), hashlib.sha256(body).digest()))
                    self.assertEqual(restored.getvalue(), body)

    def test_alignment_is_bounded(self):
        rng = random.Random(31416)
        body = self.projection([rng.randbytes(32006) for _ in range(48)])
        out = io.BytesIO()
        self.assertFalse(storage._aligned_inner(io.BytesIO(body), out, len(body), 19, 65536))
        self.assertLessEqual(out.tell(), storage.MAX_INNER_FRAME)
        for level, target in ((11, 65536), (22, 3)):
            with self.assertRaises(ValueError):
                storage._aligned_inner(io.BytesIO(body), io.BytesIO(), len(body), level, target)
        for invalid in (b'\x02{}\x01\x02x', b'\x02{}\x02\x02\x08short', b'\x02{}\x00\x00x'):
            with self.assertRaises(ValueError):
                storage._aligned_inner(io.BytesIO(invalid), io.BytesIO(), len(invalid), 19, 65536)


if __name__ == '__main__':
    unittest.main()
