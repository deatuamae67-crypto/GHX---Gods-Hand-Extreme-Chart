import tempfile
from pathlib import Path
import unittest
import ghx
import ghx_paged as paged
import regional_models as regional
import train_models
from test_trained import raw_archive,fixture


class RegionalTests(unittest.TestCase):
    def test_partition(self):
        for blocks in range(8,150):
            for i in range(blocks):
                for k in (1,2,4,8):
                    self.assertEqual(regional.region(i,blocks,8)//(8//k),regional.region(i,blocks,k))
    def test_single_bank_exact_cost(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/"chart.json";notes=fixture(src,600)
            base=root/"base.ghx";dest=root/"trained.ghx"
            raw_archive(base,notes,rows=16)
            report=regional.evaluate(base,600)
            actual=train_models.train(base,dest,600,force=True)
            self.assertEqual(report["candidates"][0]["candidate_bytes"],actual["candidate_bytes"])
            self.assertEqual(report["candidates"][0]["trained_blocks"],actual["trained_blocks"])
            self.assertEqual(report["source_bytes"],base.stat().st_size)
            self.assertEqual(report["smallest_cost"]["candidate_bytes"],
                             min([base.stat().st_size]+[x["candidate_bytes"] for x in report["candidates"]]))
            self.assertFalse(report["published_archive"])
            self.assertTrue(report["inverses_checked"])
            self.assertEqual([x["banks"] for x in report["candidates"]],[1,2,4,8])
            with self.assertRaises(ValueError):regional.evaluate(base,599)
            with self.assertRaises(ValueError):regional.evaluate(base,600,(3,))
    def test_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/"empty.json";src.write_text('{"song":{"notes":[]}}')
            base=root/"base.ghx";dest=root/"forced.ghx"
            paged.pack(src,base,"fast",compact_blocks=True)
            report=regional.evaluate(base)
            actual=train_models.train(base,dest,force=True)
            self.assertEqual(report["candidates"][0]["candidate_bytes"],actual["candidate_bytes"])
            self.assertEqual(report["smallest_cost"]["banks"],0)

if __name__=="__main__":unittest.main()
