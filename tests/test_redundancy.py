import tempfile
from pathlib import Path
import unittest
import ghx
import validate_paged
import redundancy_research as r
from redundancy_benchmark import fixture,pack_focused

class RedundancyTests(unittest.TestCase):
    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for kind in ("identical","stacks","periodic","irregular"):
                src=root/"source.json";base=root/"base.ghx";wrapped=root/"candidate.gxr";back=root/"back.ghx"
                expected=fixture(src,1000,kind)
                pack_focused(src,base,4096,1000)
                self.assertEqual(validate_paged.validate(base,1000)["record_sha256"],expected)
                info=r.pack(base,wrapped,65536)
                self.assertEqual(r.restore(wrapped,back,base.stat().st_size),info["source_sha256"])
                self.assertEqual(base.read_bytes(),back.read_bytes())
                with self.assertRaises(ValueError):r.restore(wrapped,back,base.stat().st_size)
                bad=root/"bad.gxr";changed=bytearray(wrapped.read_bytes());changed[-1]^=1;bad.write_bytes(changed)
                refused=root/"refused.ghx"
                with self.assertRaises(ValueError):r.restore(bad,refused,base.stat().st_size)
                self.assertFalse(refused.exists())
                with self.assertRaises(ValueError):r.restore(wrapped,refused,base.stat().st_size-1)
                self.assertFalse(refused.exists())
                base.unlink();wrapped.unlink();back.unlink()
if __name__=="__main__":unittest.main()
