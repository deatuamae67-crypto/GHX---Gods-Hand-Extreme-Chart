"""Actual-file regression tests for revision 8 and global layout selection."""
import json
from pathlib import Path
import tempfile
import unittest
import zlib

import ghx
import ghx_grouped as grouped
import ghx_paged as paged
import train_models
import validate_paged


class GroupedLayoutSearchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / "source.json"
        notes = [[i // 3, i % 4, i % 7, "type"] for i in range(90)]
        notes[9] = notes[8][:]
        self.source.write_text(json.dumps({"song": {"notes": [
            {"sectionNotes": notes[:45], "bpm": 120},
            {"sectionNotes": []},
            {"sectionNotes": notes[45:]}
        ]}}), encoding="utf-8")
        self.count = len(notes)

    def test_grouped_search_matches_explicit_file_enumeration(self):
        # Each candidate is materialized independently, including candidates
        # descended from nonwinning bases. Compare complete file lengths.
        candidates = []
        reports = []
        size, rows = 96, 1
        for revision, section_rows in ((3, 0), (4, 0), (6, 2)):
            base = self.root / f"base-{revision}.ghx"
            if revision == 4:
                # Match the optimizer's compact reframe path, not a second
                # independently encoded baseline. No section paging here.
                self.assertEqual(paged.reframe(self.root / "base-3.ghx", base,
                                               True, max_notes=self.count), self.count)
            else:
                self.assertEqual(paged.pack(self.source, base, "fast", size, rows,
                                            True, self.count, False,
                                            revision != 3, section_rows or None), self.count)
            variants = [(base, revision)]
            if revision != 3:
                trained = self.root / f"trained-{revision}.ghx"
                report = train_models.train(base, trained, self.count, force=True)
                self.assertEqual(report["actual_notes"], self.count)
                variants.append((trained, revision + 1))
            for path, rev in variants:
                candidates.append(((path.stat().st_size, size, rows, False,
                                    rev, section_rows, 0, rev), path))
                reports.append(validate_paged.validate(path, self.count))
                if rev == 3:
                    continue
                for width in (16, 64, 256):
                    target = self.root / f"group-{rev}-{width}.ghx"
                    result = grouped.reframe(path, target, (width,), self.count, True)
                    self.assertEqual(result["group_width"], width)
                    self.assertEqual(result["actual_notes"], self.count)
                    candidates.append(((target.stat().st_size, size, rows, False,
                                        8, section_rows, width, rev), target))
                    reports.append(validate_paged.validate(target, self.count))
        best, expected = min(candidates, key=lambda x: x[0])
        dest = self.root / "optimized.ghx"
        report = paged.optimize(self.source, dest, "fast", (size,), (rows,),
                                True, self.count, section_targets=(2,),
                                train=True, group_targets=(256, 16, 64))
        actual = (report["bytes"], report["block_size"], report["page_rows"],
                  report["adaptive"], report["revision"], report["section_rows"],
                  report["directory_groups"], report["base_revision"])
        self.assertEqual(actual, best)
        self.assertEqual(report["candidates"], len(candidates))
        self.assertEqual(dest.read_bytes(), expected.read_bytes())
        self.assertEqual({r["actual_notes"] for r in reports}, {self.count})
        self.assertEqual(len({r["record_sha256"] for r in reports}), 1)

    def test_group_roundtrip_and_authenticated_corruption(self):
        base, wrapped, restored = (self.root / (name + ".ghx")
                                   for name in ("base", "wrapped", "restored"))
        paged.pack(self.source, base, "fast", 96, 1, True, self.count,
                   False, True, 2)
        original = validate_paged.validate(base, self.count)
        grouped.reframe(base, wrapped, (16,), self.count, True)
        with paged.PagedReader(base) as a, paged.PagedReader(wrapped) as b:
            self.assertEqual(b.revision, 8)
            self.assertEqual(b.base_revision, 6)
            self.assertGreater(b.page_count, 16)
            self.assertEqual(list(a.records()), list(b.records()))
            self.assertEqual([a.entry(i) for i in range(a.page_count)],
                             [b.entry(i) for i in range(b.page_count)])
            directory = b.directory
            group_payload = directory + b.grouped.table
        self.assertEqual(validate_paged.validate(wrapped, self.count), original)
        grouped.reframe(wrapped, restored, (0,), self.count, True)
        self.assertEqual(validate_paged.validate(restored, self.count), original)
        with paged.PagedReader(restored) as r:
            self.assertEqual(r.revision, 6)
        data = wrapped.read_bytes()
        for offset in (directory, group_payload):
            corrupt = bytearray(data)
            corrupt[offset] ^= 1
            wrapped.write_bytes(corrupt)
            with self.assertRaises((ValueError, zlib.error, EOFError)):
                validate_paged.validate(wrapped, self.count)

    def test_invalid_search_does_not_publish(self):
        for widths, groups in (((0,), (16,)), ((1,), (17,))):
            dest = self.root / "refused.ghx"
            with self.assertRaises(ValueError):
                paged.optimize(self.source, dest, "fast", (96,), widths,
                               True, self.count, group_targets=groups)
            self.assertFalse(dest.exists())


if __name__ == "__main__":
    unittest.main()
