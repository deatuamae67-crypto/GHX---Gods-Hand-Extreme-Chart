import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import ghx
import ghx_edit
import validate_ghx


class EditTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.src = self.root/"chart.json"
        self.src.write_text('{"song":{"events":[[1,"x"]],"notes":[{"sectionNotes":[[0,0,0],[1,1,1],[1,1,1],[3,3,3]]},{"sectionNotes":[[4,0,4],[5,1,5],[6,2,6],[7,3,7]]}]}}', encoding="utf-8")
        self.old = self.root/"old.ghx"
        self.new = self.root/"new.ghx"

    def record_list(self, path):
        with ghx.Reader(path) as reader:
            return list(reader.records())

    def test_selective_indexed_transaction(self):
        ghx.pack(self.src,self.old,"fast",32,indexed=True)
        before=self.old.read_bytes()
        plan={"operations":[
            {"op":"insert","index":2,"section":0,"note":[1,1,1]},
            {"op":"delete","index":2},
            {"op":"replace","index":3,"section":0,"note":[3,7,100]},
            {"op":"insert","index":8,"section":1,"note":[8,0,0]},
        ]}
        expected=self.record_list(self.old)
        expected[3]=(0,[3,7,100])
        expected.append((1,[8,0,0]))
        result=ghx_edit.edit(self.old,self.new,plan,"fast",32)
        self.assertEqual(self.record_list(self.new),expected)
        self.assertEqual(result["actual_notes"],9)
        self.assertEqual(result["rewritten_source_blocks"],1)
        self.assertEqual(result["copied_blocks"],3)
        self.assertEqual(self.old.read_bytes(),before)
        self.assertEqual(validate_ghx.validate(self.new)["actual_notes"],9)
        with ghx.Reader(self.old) as old, ghx.Reader(self.new) as new:
            self.assertEqual(old.chart,new.chart)
            self.assertEqual(new.revision,2)
            old_blocks=[ghx_edit.raw_block(old,i)[0] for i in range(len(old.offsets))]
            new_blocks=[ghx_edit.raw_block(new,i)[0] for i in range(len(new.offsets))]
            for i in (0,2,3):
                self.assertIn(old_blocks[i],new_blocks)
            self.assertEqual(max(t[2] for t in new.temporal),103)
            digest=hashlib.sha256()
            for i in range(len(new.offsets)):
                digest.update(ghx_edit.raw_block(new,i)[1])
            self.assertEqual(digest.hexdigest(),result["record_sha256"])

    def test_delete_all_then_insert_empty(self):
        ghx.pack(self.src,self.old,"fast",32)
        ghx_edit.edit(self.old,self.new,{"operations":[{"op":"delete","index":i}
                      for i in range(8)]},"fast")
        self.assertEqual(self.record_list(self.new),[])
        dest=self.root/"again.ghx"
        result=ghx_edit.edit(self.new,dest,{"operations":[
            {"op":"insert","index":0,"section":0,"note":[1,0,0]},
            {"op":"insert","index":0,"section":0,"note":[1,0,0]}]},"fast")
        self.assertEqual(result["actual_notes"],2)
        self.assertEqual(self.record_list(dest),[(0,[1,0,0])]*2)

    def test_noop_preserves_blocks_and_source(self):
        ghx.pack(self.src,self.old,"fast",32,indexed=True)
        result=ghx_edit.edit(self.old,self.new,{"operations":[]},"fast")
        self.assertEqual(result["new_blocks"],0)
        self.assertEqual(self.old.read_bytes(),self.new.read_bytes())

    def test_reject_conflicts_bad_order_and_existing_output(self):
        ghx.pack(self.src,self.old,"fast",32)
        before=self.old.read_bytes()
        for operations in [
                [{"op":"delete","index":2},{"op":"delete","index":2}],
                [{"op":"delete","index":8}],
                [{"op":"insert","index":0,"section":1,"note":[1,0,0]}],
                [{"op":"replace","index":0,"section":0,"note":[1,0]}],
                [{"op":"insert","index":0,"section":0,"note":[1,0,0],"count":100}],
                [{"op":"insert","index":8,"section":0,"note":[1,0,0]}]]:
            with self.assertRaises(ValueError):
                ghx_edit.edit(self.old,self.new,{"operations":operations},"fast")
            self.assertFalse(self.new.exists())
            self.assertEqual(self.old.read_bytes(),before)
        self.new.write_bytes(b"existing")
        with self.assertRaises(ValueError):
            ghx_edit.edit(self.old,self.new,{"operations":[]},"fast")
        self.assertEqual(self.new.read_bytes(),b"existing")

    def test_corrupt_source_and_failed_publication(self):
        ghx.pack(self.src,self.old,"fast",32,indexed=True)
        raw=self.old.read_bytes()
        bad=bytearray(raw)
        bad[8+20]^=1
        self.old.write_bytes(bad)
        with self.assertRaises(ValueError):
            ghx_edit.edit(self.old,self.new,{"operations":[]},"fast")
        self.assertFalse(self.new.exists())
        self.old.write_bytes(raw)
        with patch("ghx_edit.os.link",side_effect=OSError("simulated publication failure")):
            with self.assertRaises(OSError):
                ghx_edit.edit(self.old,self.new,{"operations":[]},"fast")
        self.assertFalse(self.new.exists())
        self.assertEqual(self.old.read_bytes(),raw)
        self.assertFalse(list(self.root.glob(".ghx-edit-*")))


if __name__=="__main__":
    unittest.main()
