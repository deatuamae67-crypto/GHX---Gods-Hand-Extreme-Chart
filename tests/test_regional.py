import tempfile
from pathlib import Path
import unittest
import ghx
import ghx_paged as paged
import regional_models as regional
import train_models
import ghx_trained as trained
import validate_paged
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
    def test_adaptive_selectors(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/"chart.json";notes=fixture(src,600)
            base=root/"base.ghx";raw_archive(base,notes,rows=16)
            with paged.PagedReader(base) as r:
                codec,n,size,digest,payload=r.block_payload(0)
                raw=r.decode_payload(codec,payload,size)
            columns=trained.columns(raw)
            banks=[[[16]*256 for _ in range(5)],
                   [trained.normalize([stream.count(b) for b in range(256)]) for stream in columns[1]]]
            encodings,block,column=regional.select_models(columns,banks)
            self.assertEqual(len(block),1+min(map(len,encodings)))
            for mode,data in (("block",block),("column",column)):
                for independent in (False,True):
                    self.assertEqual(regional.decode_selected(data,size,banks,mode,independent),raw)
            for mode,bad in (("block",bytes([255])+block[1:]),("column",bytes([255,255])+column[2:]),
                             ("column",bytes([0])),("block",b"")):
                with self.assertRaises(ValueError):regional.decode_selected(bad,size,banks,mode)
            report=regional.evaluate(base,600,adaptive=True)
            self.assertEqual(len(report["candidates"]),13)
            self.assertEqual(report["hypothetical_gain_bytes"],
                report["smallest_production_cost"]["candidate_bytes"]-report["smallest_cost"]["candidate_bytes"])
            for c in report["candidates"]:
                self.assertEqual(sum(c["selected_assignments"].values()),c["trained_blocks"])
                self.assertEqual(c["selector_bytes"],sum(n*{"implicit":0,"block":1,"column":2}[mode] for mode,n in c["selected_assignments"].items()))
                if c["assignment"]!="hybrid":self.assertTrue(set(c["selected_assignments"])<={c["assignment"]})
            self.assertFalse(report["published_archive"])
            self.assertEqual(validate_paged.validate(base)["record_sha256"],report["record_sha256"])
    def test_section_layout(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/"chart.json";fixture(src,600)
            base=root/"section.ghx";dest=root/"trained.ghx"
            paged.pack(src,base,"fast",1024,7,True,600,False,True,1)
            report=regional.evaluate(base,600,adaptive=True)
            actual=train_models.train(base,dest,600,force=True)
            self.assertEqual(report["source_revision"],6)
            self.assertEqual(report["candidates"][0]["wire_status"],"revision7")
            self.assertEqual(report["candidates"][0]["candidate_bytes"],actual["candidate_bytes"])
            self.assertEqual(validate_paged.validate(base),validate_paged.validate(dest))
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
