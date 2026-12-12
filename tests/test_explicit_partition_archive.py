"""Full archive comparison and occurrence audit for optional block reblocking."""
import hashlib
from pathlib import Path
import tempfile
import unittest
import ghx
import ghx_paged as paged
import explicit_ordinal_research as explicit
import select_explicit_partition as select
import explicit_partition_search as search
import audit_explicit_ordinal as audit
import extended_explicit_id_research as codecs

class ExplicitPartitionArchive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:codecs.zstd();codecs.brotli()
        except RuntimeError as exc:raise unittest.SkipTest(str(exc))

    def test_complete_comparison(self):
        for kind,n in (("identical",10000),("unique",5003)):
            with self.subTest(kind=kind),tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);source=root/"chart.json";base=root/"base.ghx"
                notes=[b"[%d,1,0]"%(0 if kind=="identical" else i) for i in range(n)]
                source.write_bytes(b'{"song":{"notes":[{"sectionNotes":['+b','.join(notes)+b']}]}}')
                digest=hashlib.sha256(b''.join(ghx.RECORD.pack(0,len(note))+note for note in notes)).hexdigest()
                paged.pack(source,base,"fast",4096,16,False,n,False,True)
                with paged.PagedReader(base) as r:self.assertGreater(r.block_count,1)
                legacy=root/"legacy.ghxo";merged=root/"merged.ghxo";selected=root/"selected.ghxo"
                a=explicit.build(base,legacy,version=6,max_notes=n)
                b=explicit.build(base,merged,version=6,max_notes=n,merge_source_blocks=True)
                c=select.build(base,selected,version=6,max_notes=n)
                self.assertEqual(c["total_bytes"],min(a["total_bytes"],b["total_bytes"]))
                self.assertEqual(selected.read_bytes(),(legacy if a["total_bytes"]<=b["total_bytes"] else merged).read_bytes())
                for path,report in ((legacy,a),(merged,b),(selected,c)):
                    self.assertEqual(report["explicit_ids"],n)
                    self.assertEqual(report["record_sha256"],digest)
                    with explicit.View(path,n) as view:
                        self.assertTrue(audit.check_occurrences(view,source,n)["source_match"])
                        for i in (0,255,256,4095,4096,n-1):self.assertEqual(view.record_at(i),(0,notes[i]))
                if kind=="identical":self.assertLess(b["blocks"],a["blocks"])
                grid=root/"grid.ghxo"
                result=select.build(base,grid,version=6,max_notes=n,search_grid=True)
                self.assertEqual(len(result["policy_trials"]),8)
                self.assertEqual([item["policy"] for item in result["policy_trials"]],[policy.settings() for policy in search.GRID])
                self.assertEqual(result["legacy_bytes"],a["total_bytes"])
                self.assertEqual(result["merged_bytes"],b["total_bytes"])
                self.assertEqual(result["selected_policy"],search.winner([item["total_bytes"] for item in result["policy_trials"]]))
                self.assertLessEqual(result["total_bytes"],c["total_bytes"])
                self.assertEqual(result["total_bytes"],grid.stat().st_size)
                with explicit.View(grid,n) as view:
                    self.assertTrue(audit.check_occurrences(view,source,n)["source_match"])
                    self.assertEqual(view.record_hash.hex(),digest)
                with self.assertRaises(ValueError):select.build(base,root/"bad-grid",search_grid=True,key_limit=256)
                self.assertFalse((root/"bad-grid").exists())
                for args in (dict(raw_target=8),dict(key_limit=0),dict(merge_source_blocks=1)):
                    bad=root/"bad.ghxo"
                    with self.assertRaises(ValueError):explicit.build(base,bad,version=6,max_notes=n,**args)
                    self.assertFalse(bad.exists())

if __name__=="__main__":unittest.main()
