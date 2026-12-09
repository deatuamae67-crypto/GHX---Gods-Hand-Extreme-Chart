"""Small budget checks; the large boundary test is separate from unit tests."""
from io import BytesIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import ghx
import validate_ghx
from ghx_limits import manifest_budget


class ManifestBudgetTests(unittest.TestCase):
    def test_policy(self):
        for value in ("0","-1","+1","1.5","", " 1024","1"*30):
            with patch.dict("os.environ",{"GHX_MAX_MANIFEST_BYTES":value}):
                with self.assertRaises(ValueError):manifest_budget()
        with patch.dict("os.environ",{"GHX_MAX_MANIFEST_BYTES":str(128<<20)}):
            self.assertEqual(manifest_budget(),128<<20)

    def test_plain_and_compressed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/"src.json"
            src.write_text('{"song":{"notes":[{"sectionNotes":[[1,0,0],[1,0,0]],'
                           '"tag":"'+"text"*4096+'"}]}}',encoding="utf-8")
            for compact in (False,True):
                dst=root/f"{compact}.ghx"
                with patch.dict("os.environ",{"GHX_MAX_MANIFEST_BYTES":"32768"}):
                    self.assertEqual(ghx.pack(src,dst,"fast",indexed=True,compressed_manifest=compact),2)
                    self.assertEqual(ghx.verify(dst,src),2)
                    self.assertEqual(validate_ghx.validate(dst)["actual_notes"],2)
                with patch.dict("os.environ",{"GHX_MAX_MANIFEST_BYTES":"4096"}):
                    for check in (ghx.verify,validate_ghx.validate):
                        with self.assertRaises(ValueError):check(dst)
                    refused=root/"refused.ghx"
                    with self.assertRaises(ValueError):ghx.pack(src,refused,"fast")
                    self.assertFalse(refused.exists())

    def test_geometric_metadata_reader(self):
        from io import StringIO
        value="x"*300000
        with patch.dict("os.environ",{"GHX_MAX_MANIFEST_BYTES":"400000"}):
            self.assertEqual(ghx.JSONStream(StringIO('"'+value+'"')).value(),value)
        with patch.dict("os.environ",{"GHX_MAX_MANIFEST_BYTES":"200000"}):
            with self.assertRaises(ValueError):
                ghx.JSONStream(StringIO('"'+value+'"')).value()

    def test_compressed_field_overflow_falls_back(self):
        # Exercise the branch with a deliberately reduced envelope field limit.
        with patch("ghx.COMPRESSED_MANIFEST_MAX",8):
            raw=b"x"*100
            out=BytesIO()
            self.assertFalse(ghx.write_manifest(out,raw,True))
            self.assertEqual(out.getvalue()[:100],raw)
            self.assertEqual(out.getvalue()[100:104],b"GHXE")


if __name__=="__main__":
    unittest.main()
