"""Corpus rules for the offline two-build comparison."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from mod_chart_benchmark import describe, discover


class CorpusTests(unittest.TestCase):
    def test_selected_packs_and_exact_duplicates(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            packs = root / "packs.txt"
            packs.write_text("# packs\nsource org/project ref\npack a\npack b\n"
                             "drive remote name=id\nlocal extras\npreserve archived\n",
                             encoding="utf-8")
            mods = root / "mods"
            data = b'{"song":{"notes":[{"sectionNotes":[[-0.001,1,0,null],[-0.001,1,0,null]]}]}}' + b" " * 100
            for name in ("pack a", "pack b", "other", "local extras", "preserve archived"):
                path = mods / name / "nested" / "data" / "chart.json"
                path.parent.mkdir(parents=True)
                path.write_bytes(data if name.startswith("pack") else data + name.encode())
            folder = mods / "pack b" / "charts"
            folder.mkdir()
            (folder / "events.json").write_bytes(data + b" ")
            (folder / "pointer.json").write_bytes(b"x" * 145)
            (folder.parent / "other.json").write_bytes(data + b"  ")
            (folder / "variant.JSON").write_bytes(data + b"   ")
            charts = list(discover(mods, packs))
            self.assertEqual([row[0].as_posix() for row in charts],
                             ["pack a/nested/data/chart.json", "pack b/charts/variant.JSON"])
            self.assertEqual(describe(charts[0][2]), (2, -1))

    def test_large_sample_is_separate_and_bounded(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            packs = root / "packs.txt"
            packs.write_text("sample\n", encoding="utf-8")
            directory = root / "mods" / "sample" / "data"
            directory.mkdir(parents=True)
            for size in (6_000_000, 6_000_001, 24_000_000, 24_000_001):
                with (directory / f"{size}.json").open("wb") as stream:
                    stream.truncate(size)
            standard = discover(root / "mods", packs)
            large = discover(root / "mods", packs, large=True)
            self.assertEqual([len(data) for _, _, data in standard], [6_000_000])
            self.assertEqual(sorted(len(data) for _, _, data in large), [6_000_001, 24_000_000])

    def test_empty_or_invalid_charts_are_not_benchmarks(self):
        for data in (b'{"song":{"notes":[]}}', b'{"song":{"notes":[]}}\0',
                     b'{"song":{"notes":[{"sectionNotes":[[1e999999999,0,0]]}]}}',
                     b'{"song":{"notes":[{"sectionNotes":[[1,"lane",0]]}]}}'):
            with self.assertRaises(ValueError):
                describe(data)
