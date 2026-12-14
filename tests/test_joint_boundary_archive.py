"""Joint page selection is provisional until the complete archive has been compared."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import explicit_block_partition as partitioning
import explicit_ordinal_research as explicit
import extended_explicit_id_research as codecs
import ghx
import ghx_paged as paged
import select_explicit_partition as select


class JointArchives(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            codecs.zstd()
            codecs.brotli()
        except RuntimeError as exc:
            raise unittest.SkipTest(str(exc))

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src, self.base, self.dest = (self.root / p for p in ('in.json', 'base.ghx', 'out.ghxo'))
        self.notes = [b'[%d,0,0]' % (i % 257) for i in range(1297)]
        self.digest = hashlib.sha256(b''.join(ghx.RECORD.pack(0, len(n)) + n for n in self.notes)).hexdigest()
        self.src.write_bytes(b'{"song":{"notes":[{"sectionNotes":[' + b','.join(self.notes) + b']}]}}')
        paged.pack(self.src, self.base, 'fast', 4096, 8, False, len(self.notes), False, True)

    def verify(self, report, path, width, version):
        self.assertEqual(report['record_sha256'], self.digest)
        trials = report['policy_trials']
        self.assertEqual(len(trials), 2 * width)
        self.assertEqual([row['joint_search'] for row in trials], [False] * width + [True] * width)
        sizes = [row['total_bytes'] for row in trials]
        self.assertEqual(sizes.index(min(sizes)), report['selected_policy'])
        self.assertEqual(sizes[report['selected_policy']], path.stat().st_size)
        self.assertEqual(report['best_baseline_bytes'], min(sizes[:width]))
        self.assertLessEqual(report['total_bytes'], report['best_baseline_bytes'])
        self.assertLessEqual(report['max_raw_page_bytes'], 384)
        with explicit.View(path, len(self.notes)) as view:
            self.assertEqual(view.version, version)
            self.assertEqual(view.audit(self.digest)['explicit_ids'], len(self.notes))
            self.assertEqual([view.record_at(i) for i in range(view.total)], [(0, n) for n in self.notes])

    def test_complete_comparison_and_cli(self):
        start = self.base.read_bytes()
        report = select.build(self.base, self.dest, version=6, max_page_bytes=384, compare_joint=True)
        self.verify(report, self.dest, 2, 6)
        other = self.root / 'cli.ghxo'
        args = [sys.executable, select.__file__, self.base, other, '--compare-joint', '--max-page-bytes', '384']
        cli = json.loads(subprocess.check_output(args))
        self.verify(cli, other, 2, 6)
        self.assertEqual(self.dest.read_bytes(), other.read_bytes())
        self.assertEqual(self.base.read_bytes(), start)

    def test_v5_grid(self):
        report = select.build(self.base, self.dest, version=5, compare_joint=True,
                              search_grid=True, max_page_bytes=384)
        self.verify(report, self.dest, 8, 5)

    def test_ordinal_alignment_crosses_input_frames(self):
        report = explicit.build(self.base, self.dest, version=6, align_rows=256, merge_source_blocks=True,
                                raw_target=7 << 20)
        self.assertEqual(report['record_sha256'], self.digest)
        with explicit.View(self.dest, len(self.notes)) as view:
            self.assertEqual([view.reader.block_payload(i)[1] for i in range(view.blocks)],
                             [256, 256, 256, 256, 256, 17])
            self.assertEqual([view.record_at(i) for i in range(view.total)], [(0, n) for n in self.notes])
        rows = [ghx.RECORD.pack(0, len(n)) + n for n in self.notes]
        pieces = [(b''.join(rows[i:i+7]), len(rows[i:i+7])) for i in range(0, len(rows), 7)]
        parts = list(partitioning.partition(pieces, target=151, key_limit=4, merge=True, align_rows=23))
        self.assertEqual(b''.join(raw for raw, _ in parts), b''.join(rows))
        boundaries = set()
        count = 0
        for raw, n in parts:
            self.assertLessEqual(len(raw), 151)
            self.assertLessEqual(n, 4)
            count += n
            boundaries.add(count)
        self.assertTrue(set(range(23, len(rows), 23)) <= boundaries)
        for setting in (False, 1.0, -1, 1048577):
            with self.assertRaises(ValueError):
                list(partitioning.partition(pieces, merge=True, align_rows=setting))
        with self.assertRaises(ValueError):
            list(partitioning.partition(pieces, align_rows=16))

    def test_invalid_or_partial_plan_cannot_publish(self):
        opts = dict(version=6, joint_search=True, local_stride=None)
        for settings in (dict(version=4), dict(max_page_bytes=383), dict(local_stride=65536),
                         dict(joint_search=1), dict(max_notes=len(self.notes)-1), dict(global_stride=4096.0),
                         dict(max_notes=True), dict(max_notes=-1)):
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                explicit.build(self.base, self.dest, **(opts | settings))
            self.assertFalse(self.dest.exists())
        for settings in (dict(version=4), dict(local_stride=256), dict(joint_search=True),
                         dict(compare_joint=1), dict(max_page_bytes=383)):
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                select.build(self.base, self.dest, **(dict(compare_joint=True) | settings))
            self.assertFalse(self.dest.exists())


if __name__ == '__main__':
    unittest.main()
