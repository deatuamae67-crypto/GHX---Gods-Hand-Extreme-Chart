"""Selection and mixed explicit blocks without changing note IDs."""
import hashlib
import unittest
import explicit_id_audit_research as a
import compact_explicit_directory_research as c
import compact_explicit_dictionary_research as d
import explicit_id_profile_research as e
import extended_explicit_id_research as x
from test_explicit_id_profile import fixture


class AdaptiveExplicitProfile(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try: x.zstd(); x.brotli()
        except RuntimeError as exc: raise unittest.SkipTest(str(exc))

    def test_select_and_mixed_audit(self):
        originals=[]; blocks=[]; total=0; gains=ties=0
        for k,kind in ((1,'cycle'),(2,'cycle'),(2,'rare'),(256,'uniform'),(1024,'rare')):
            raw,ids,keys=fixture(5003,k,kind); digest=hashlib.sha256(raw).digest()
            parent,_=c.candidates(raw,(4096,))[0]
            self.assertEqual(a.select_payload(parent,len(raw)),(54,parent))
            tag,wire=a.select_payload(parent,len(raw),allow_ghe5=True)
            self.assertLessEqual(len(wire),len(parent))
            self.assertEqual(tag,55 if len(wire)<len(parent) else 54)
            gains+=tag==55; ties+=tag==54
            old=c.View(parent,len(raw));v=a.view_for(tag,wire,len(raw),allow_ghe5=True)
            self.assertEqual(v.data,old.data); self.assertEqual(v.directory,old.directory)
            self.assertEqual(v.keys,old.keys);v.verify(digest)
            self.assertEqual(e.decode_view(v),raw)
            for i in (0,255,256,4095,4096,len(ids)-1):
                self.assertEqual(v.record_at(i),keys[ids[i]])
            originals.append(raw);blocks.append((tag,len(ids),len(raw),digest,wire));total+=len(ids)
        self.assertGreater(gains,0);self.assertGreater(ties,0)
        report=a.audit_blocks(blocks,total,total,allow_ghe5=True)
        self.assertEqual(report['tag_counts'],{54:ties,55:gains})
        self.assertEqual(report['record_sha256'],hashlib.sha256(b''.join(originals)).hexdigest())
        self.assertEqual(report['explicit_ids'],total)
        with self.assertRaises(ValueError):a.audit_blocks(blocks,total,total)
        for tag,n,size,digest,wire in blocks:
            with self.assertRaises(ValueError):a.view_for(109-tag,wire,size,allow_ghe5=True)
            with self.assertRaises(ValueError):a.view_for(53,wire,size,allow_ghe5=True)


if __name__=='__main__':unittest.main()
