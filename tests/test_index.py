import tempfile
import unittest
from pathlib import Path
from decimal import Decimal
import ghx
import ghx_index
import validate_ghx


class IndexTests(unittest.TestCase):
    def test_exact_endpoint(self):
        for a,b,want in [
            ("-100","100","0"),("-100","99.999","-0.001"),
            ("-100","100.001","0.001"),("999","1","1000"),
            ("1.2345678901234567890123456789","0.0000000000000000000000000001",
             "1.2345678901234567890123456790"),
            ("5","-1","5"),("0","1e-100000","1e-100000")]:
            self.assertEqual(ghx_index.endpoint(a,b),Decimal(want))
        with self.assertRaises(ValueError):
            ghx_index.endpoint("1","1e-5000")

    def test_pack_upgrade_and_invalid_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            src,old,indexed,upgraded,out=[root/x for x in ("chart.json","old.ghx","indexed.ghx","upgrade.ghx","out.json")]
            src.write_text('{"song":{"notes":[{"sectionNotes":[[1.234567890123456789,0,100],[1.234567890123456789,0,100],[-9,1,1],[9,2,-1]]}]}}',encoding="utf-8")
            self.assertEqual(ghx.pack(src,old,"fast",40),4)
            self.assertEqual(ghx.pack(src,indexed,"fast",40,indexed=True),4)
            self.assertEqual(ghx.add_index(old,upgraded),4)
            self.assertEqual(indexed.read_bytes(),upgraded.read_bytes())
            with ghx.Reader(old) as r:
                stop=r.end
            self.assertEqual(old.read_bytes()[8:stop],upgraded.read_bytes()[8:stop])
            self.assertEqual(ghx.verify(upgraded,src),4)
            self.assertEqual(validate_ghx.validate(upgraded)["actual_notes"],4)
            self.assertEqual(ghx.unpack(upgraded,out),4)
            with ghx.Reader(upgraded) as r:
                meta=r.manifest
                stop=r.end
            meta["temporal"][0]=["1000","1001","1002"]
            encoded=ghx.encode_json(meta).encode()
            corrupt=upgraded.read_bytes()[:stop]+encoded+ghx.FOOTER.pack(b"GHXE",stop,len(encoded),ghx.digest(encoded))
            upgraded.write_bytes(corrupt)
            for validator in (ghx.verify,validate_ghx.validate):
                with self.assertRaises(ValueError):
                    validator(upgraded)

    def test_empty_and_optimized(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            src,dest=root/"chart.json",root/"chart.ghx"
            src.write_text('{"song":{"notes":[{"sectionNotes":[]}]}}',encoding="utf-8")
            self.assertEqual(ghx.pack(src,dest,"fast",indexed=True),0)
            self.assertEqual(validate_ghx.validate(dest)["actual_notes"],0)
            src.write_text('{"song":{"notes":[{"sectionNotes":[[0,0,0],[1,1,2]]}]}}',encoding="utf-8")
            n,_=ghx.optimize(src,dest,"fast",[16,64],indexed=True)
            self.assertEqual(n,2)
            self.assertEqual(ghx.verify(dest,src),2)


if __name__=="__main__":
    unittest.main()
