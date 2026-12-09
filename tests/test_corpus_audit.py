import tempfile
from pathlib import Path
from decimal import Decimal
import unittest
import ghx
import ghx_thr
import corpus_audit as audit

class CorpusAuditTests(unittest.TestCase):
    def test_exact_value_comparison(self):
        self.assertTrue(audit.exact_values([Decimal("1.0"),0],[1,Decimal("0.00")]))
        self.assertFalse(audit.exact_values(Decimal("-0.0"),0))
        self.assertFalse(audit.exact_values(True,1))
        self.assertFalse(audit.exact_values(Decimal("0.1"),Decimal.from_float(0.1)))
    def test_json_and_thr(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/"chart.json";flat=root/"source.ghx";thr=root/"source.thr"
            notes=[[i*2,i%4,i%8,"type"] for i in range(50)];notes[12]=notes[11]
            src.write_text(ghx.encode_json({"song":{"keyCount":4,"notes":[{"sectionNotes":notes}]}}))
            original=src.read_bytes()
            report=audit.audit(src,("fast",),(256,),50)
            self.assertTrue(report["verified"]);self.assertEqual(report["notes"],50)
            self.assertIsNotNone(report["best_thr"]);self.assertEqual(src.read_bytes(),original)
            self.assertEqual(len([x for x in report["results"] if x["format"]=="GHX"]),4)
            self.assertTrue(all(x["record_sha256"]==report["record_sha256"] for x in report["results"] if x["format"]=="GHX"))
            ghx.pack(src,flat,"fast");ghx_thr.export_thr(flat,thr)
            report=audit.audit(thr,("fast",),(256,),50,compare_thrs=False)
            self.assertTrue(report["verified"]);self.assertFalse(report["source_size_comparable"])
            with self.assertRaises(ValueError):audit.audit(src,limit=49)
    def test_unrepresentable_thr(self):
        with tempfile.TemporaryDirectory() as tmp:
            src=Path(tmp)/"source.json"
            src.write_text('{"song":{"keyCount":4,"notes":[{"sectionNotes":[[0.1,0,0],[0.1,0,0]]}]}}')
            report=audit.audit(src,limit=2)
            self.assertTrue(report["verified"]);self.assertIsNone(report["best_thr"])
            self.assertIsNone(report["ghx_smaller_than_best_thr"])
            self.assertTrue(all(not x["comparable"] for x in report["results"] if x["format"]=="THR"))

if __name__=="__main__":unittest.main()
