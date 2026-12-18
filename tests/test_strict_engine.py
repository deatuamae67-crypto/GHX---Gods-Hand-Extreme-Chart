"""The desktop target must never hand the v10 reader a different transport."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import ghx
import strict_storage_research as storage


class EngineTransport(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src, self.dest = self.root / "source.json", self.root / "game.ghxs"
        self.notes = [b"[1.00,2,0]", b"[1.00,2,0]", b"[3e1,1,0.25]"] * 9
        self.src.write_bytes(b'{"song":{"song":"Test","bpm":120,"notes":[{"sectionNotes":['
                             + b",".join(self.notes) + b']}]}}')

    def test_triplets_and_independent_occurrences(self):
        with patch.object(ghx, "decode_json", side_effect=AssertionError("unexpected generic parser")):
            self.assertEqual(ghx._record_note(b"[0,0,0]"), [0, 0, 0])
            self.assertEqual(ghx._record_note(b"[123,2,40]"), [123, 2, 40])
        for raw in (b"[0,0,0]", b"[1000,1,25]", b"[-1.2,-2,1.3e1]", b"[ 1,2,0 ]",
                    b"[0,2,0,true]", b"[1,0,0,[1]]", b"["+b"9"*90+b",0,0]"):
            self.assertEqual(ghx._record_note(raw), ghx.decode_json(raw))
        for raw in (b"", b"[01,0,0]", b"[0,1.0,0]", b"[0,1e2,0]", b"[1,2,0.]",
                    b"[1.2,0,]", b"[+,1,0]", b"[0,,0]", b"[0,true,0]", b"[1,0,0]x]"):
            with self.assertRaises(ValueError):
                ghx._record_note(raw)
        self.src.write_bytes(b'{"song":{"notes":[{"sectionNotes":'
                             b'[[1,2,3],[1,2,3],[1,2,3,{"v":[]}],[1,2,3,{"v":[]}]]}]}}')
        ghx.pack(self.src, self.dest, profile="balanced", indexed=True)
        self.assertEqual(ghx.verify(self.dest, self.src), 4)
        with ghx.Reader(self.dest) as reader:
            records = reader.records()
            next(records)[1][0] = 999
            self.assertEqual(next(records)[1], [1, 2, 3])
            next(records)[1][3]["v"].append("changed")
            self.assertEqual(next(records)[1][3], {"v": []})
            self.assertEqual(list(records), [])

    def test_ordinary_editor_archives_without_json_or_paged_copy(self):
        for indexed in (False, True):
            source = self.root / f"authored-{indexed}.ghx"
            ghx.pack(self.src, source, "fast", block_size=110, indexed=indexed, compressed_manifest=True)
            digest = storage.validate_ghx.validate(source)["record_sha256"]
            with patch.object(storage.paged, "convert", side_effect=AssertionError), \
                 patch.object(ghx, "parse_chart", side_effect=AssertionError):
                data = storage.build(source, self.dest, len(self.notes), expected=digest, engine_v10=True)
            self.assertEqual(data["record_sha256"], digest)
            self.assertEqual(data["explicit_ids"], len(self.notes))
            self.assertGreater(data["blocks"], 1)
            with storage.open_view(self.dest, len(self.notes)) as view, ghx.Reader(source) as reader:
                records = view.snapshot(4 << 20)
                self.assertEqual(view.reader.root_chart, reader.chart)
                self.assertEqual([(i, ghx.decode_json(bytes(raw))) for i, raw in
                                  (records.at(n) for n in range(len(self.notes)))], list(reader.records()))
            self.dest.unlink()
            with self.assertRaises(ValueError):
                storage.build(source, self.dest, len(self.notes) - 1, engine_v10=True)
            broken = bytearray(source.read_bytes())
            broken[ghx.HEADER.size + ghx.BLOCK.size - 1] ^= 1
            source.write_bytes(broken)
            with self.assertRaises(ValueError):
                storage.build(source, self.dest, engine_v10=True)
            self.assertFalse(self.dest.exists())

    def test_digest_slots_and_fallback(self):
        digest = hashlib.sha256()
        for note in self.notes:
            digest.update(ghx.RECORD.pack(0, len(note))+note)
        with patch.object(storage, "_inner_frame", return_value=False), \
             patch.object(storage.metadata.codecs, "brotli", side_effect=AssertionError):
            data = storage.build(self.src, self.dest, len(self.notes), align_rows=3,
                                 engine_v10=True, expected=digest.hexdigest())
        self.assertEqual(self.dest.read_bytes()[:5], storage.SLIM_MAGIC)
        self.assertEqual(data["record_sha256"], digest.hexdigest())
        self.assertNotIn("inner_level", data)
        self.assertEqual(data["occurrence_conformance"]["source_occurrences_compared"], len(self.notes))
        self.assertEqual(data["stored_bytes"], min(t["stored_bytes"] for t in data["trials"]))
        self.assertNotIn("saved_vs_baseline", data)
        self.assertEqual(data["saved_vs_first_v10_trial"], data["trials"][0]["stored_bytes"] - data["stored_bytes"])
        self.assertEqual({t["compact_properties"] for t in data["trials"] if t["paired"]},
                         {False, True})
        for t in data["trials"]:
            self.assertEqual(t["ghxs_version"], 10)
            self.assertIn(t["outer_mode"], (0, 2, 4))
        with storage.open_view(self.dest, len(self.notes)) as view:
            direct = view.snapshot(4 << 20)
        self.assertEqual([direct.at(i) for i in range(len(self.notes))], [(0, n) for n in self.notes])

    def test_raw_zstd_rejected_before_opening_any_archive(self):
        with patch.object(storage.explicit, "View", side_effect=AssertionError):
            for optimize in (False, True):
                with self.assertRaisesRegex(ValueError, "require GHXS"):
                    storage.pack(self.src, self.dest, engine_v10=True, ghxs=False, optimize=optimize)
                self.assertFalse(self.dest.exists())

    def test_cli_and_refusals(self):
        args = [sys.executable, storage.__file__, "build", str(self.src), str(self.dest), "--engine-v10"]
        for flags in (["--format", "zstd"], ["--packing", "front"], ["--maximum"],
                      ["--fast"], ["--max-notes", "26"], ["--expected-sha256", "0"*64]):
            result = subprocess.run(args + flags, capture_output=True, timeout=60)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(self.dest.exists())
        data = json.loads(subprocess.check_output(args + ["--wr-list"], timeout=60))
        self.assertEqual(data["ghxs_version"], 10)
        self.assertEqual(data["wr_list"]["total_individual_notes"], len(self.notes))
        original = self.dest.read_bytes()
        self.assertNotEqual(subprocess.run(args, capture_output=True, timeout=60).returncode, 0)
        self.assertEqual(original, self.dest.read_bytes())


if __name__ == "__main__":
    unittest.main()
