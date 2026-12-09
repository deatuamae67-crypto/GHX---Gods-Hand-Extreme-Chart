"""Direct metadata writing and packing budget regression tests."""
import json
from pathlib import Path
import tempfile
import unittest

import ghx
import ghx_edit
import ghx_thr
import validate_ghx
from test_thr import fixture


class StandaloneTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.src=self.root/"source.json"
        self.src.write_text(json.dumps({"song":{"keyCount":4,"notes":[
            {"sectionNotes":[[1,0,0],[1,0,0]],"custom":"metadata"*1000},
            {"sectionNotes":[[2,1,1]],"custom":"metadata"*1000}]}},separators=(",",":")))

    def verify(self,path,expected):
        self.assertEqual(validate_ghx.validate(path)["actual_notes"],expected)
        with ghx.Reader(path) as reader:
            self.assertTrue(reader.compressed_manifest)
            self.assertEqual(sum(1 for _ in reader.records()),expected)

    def test_direct_manifest_and_index(self):
        for indexed in (False,True):
            a,b,c=[self.root/f"{indexed}-{name}.ghx" for name in ("plain","compact","repacked")]
            ghx.pack(self.src,a,"fast",indexed=indexed)
            ghx.pack(self.src,b,"fast",indexed=indexed,compressed_manifest=True,max_notes=3)
            ghx.repack_manifest(a,c)
            self.assertEqual(b.read_bytes(),c.read_bytes())
            self.verify(b,3)
            self.assertEqual(ghx.verify(b,self.src),3)
            self.assertLess(b.stat().st_size,a.stat().st_size)
        d=self.root/"indexed.ghx"
        ghx.add_index(self.root/"False-compact.ghx",d,compressed_manifest=True)
        self.verify(d,3)
        with ghx.Reader(d) as reader:self.assertEqual(reader.revision,2)

    def test_pack_budget_rollback(self):
        dest=self.root/"out.ghx"
        for budget in (0,2,-1,True,2**64):
            with self.assertRaises(ValueError):
                ghx.pack(self.src,dest,"fast",compressed_manifest=True,max_notes=budget)
            self.assertFalse(dest.exists())
        dest.write_bytes(b"existing")
        with self.assertRaises(ValueError):
            ghx.pack(self.src,dest,"fast",max_notes=2)
        self.assertEqual(dest.read_bytes(),b"existing")

    def test_optimizer_compares_final_envelopes(self):
        sizes=(32,64,128)
        candidates=[]
        for size in sizes:
            dst=self.root/f"{size}.ghx"
            ghx.pack(self.src,dst,"fast",size,True,True,3)
            candidates.append((dst.stat().st_size,size,dst))
        best=min(candidates)
        out=self.root/"best.ghx"
        self.assertEqual(ghx.optimize(self.src,out,"fast",sizes,True,True,3),(3,best[1]))
        self.assertEqual(out.read_bytes(),best[2].read_bytes())
        self.verify(out,3)

    def test_editor_and_thr_direct_manifest(self):
        old=self.root/"old.ghx";new=self.root/"edited.ghx"
        ghx.pack(self.src,old,"fast",indexed=True)
        ghx_edit.edit(old,new,{"operations":[{"op":"insert","index":1,
                      "section":0,"note":[1,0,0]}]},"fast",compressed_manifest=True)
        self.verify(new,4)
        src=self.root/"fixture.thr";dst=self.root/"from-thr.ghx"
        fixture(src)
        ghx_thr.import_thr(src,dst,profile="fast",indexed=True,compressed_manifest=True)
        self.assertEqual(validate_ghx.validate(dst)["actual_notes"],3)
        # Compare with the same conversion using a separate repack.
        plain=self.root/"thr-plain.ghx";repacked=self.root/"thr-repacked.ghx"
        ghx_thr.import_thr(src,plain,profile="fast",indexed=True)
        ghx.repack_manifest(plain,repacked)
        self.assertEqual(dst.read_bytes(),repacked.read_bytes())

    def test_incompressible_manifest_fallback(self):
        from io import BytesIO
        out=BytesIO()
        self.assertFalse(ghx.write_manifest(out,b"{}",True))
        self.assertEqual(out.getvalue()[:2],b"{}")
        self.assertEqual(out.getvalue()[2:6],b"GHXE")


if __name__=="__main__":
    unittest.main()
