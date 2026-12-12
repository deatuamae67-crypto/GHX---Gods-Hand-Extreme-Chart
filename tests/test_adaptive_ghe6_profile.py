"""GHE6 selection and version-bound streaming accounting."""
import hashlib
import unittest
import explicit_id_audit_research as a
import compact_explicit_directory_research as c
import compact_explicit_dictionary_research as d
import compact_explicit_header_research as h
import explicit_id_profile_research as e
import extended_explicit_id_research as x
from test_explicit_id_profile import fixture


class AdaptiveGHE6(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try: x.zstd(); x.brotli()
        except RuntimeError as exc: raise unittest.SkipTest(str(exc))

    def test_selection_and_mixed_accounting(self):
        blocks=[]; originals=[]; total=0; headers=0
        for index,(k,kind) in enumerate(((1,'cycle'),(2,'cycle'),(17,'rare'),(256,'uniform'),(1024,'rare'))):
            raw,ids,keys=fixture(5003,k,kind); digest=hashlib.sha256(raw).digest()
            parent,_=c.candidates(raw,(4096,))[0]
            v4=a.select_payload(parent,len(raw),allow_ghe5=True)
            tag,wire=a.select_payload(parent,len(raw),allow_ghe6=True)
            self.assertEqual(tag,56); self.assertLess(len(wire),len(v4[1]))
            v=a.view_for(tag,wire,len(raw),allow_ghe6=True); old=c.View(parent,len(raw))
            self.assertEqual(v.data,old.data); self.assertEqual(v.directory,old.directory)
            self.assertEqual(v.keys,old.keys); v.verify(digest)
            self.assertEqual(h.decode(wire,len(raw)),raw)
            for i in (0,255,256,4095,4096,len(ids)-1):
                self.assertEqual(v.record_at(i),keys[ids[i]])
            with self.assertRaises(ValueError): a.view_for(56,wire,len(raw),allow_ghe5=True)
            for wrong in (53,54,55):
                with self.assertRaises(ValueError): a.view_for(wrong,wire,len(raw),allow_ghe6=True)
            # Include older valid tags in the same v5 block stream.
            if index==0: tag,wire=54,parent
            elif index==1: tag,wire=55,d.compact(parent,len(raw))
            v=a.view_for(tag,wire,len(raw),allow_ghe6=True)
            headers+=v.header_size; originals.append(raw); total+=len(ids)
            blocks.append((tag,len(ids),len(raw),digest,wire))
        report=a.audit_blocks(blocks,total,total,allow_ghe6=True)
        self.assertEqual(report['tag_counts'],{54:1,55:1,56:3})
        self.assertEqual(report['header_bytes'],headers)
        self.assertEqual(report['payload_bytes'],sum(len(b[-1]) for b in blocks))
        self.assertEqual(report['payload_bytes'],sum(report[k] for k in ('header_bytes','dictionary_bytes','directory_bytes','stored_page_bytes')))
        self.assertEqual(report['record_sha256'],hashlib.sha256(b''.join(originals)).hexdigest())
        self.assertEqual(report['explicit_ids'],total)
        for allow in (False,True):
            with self.assertRaises(ValueError):a.audit_blocks(blocks,total,total,allow_ghe5=allow)
        for bad in (blocks[:-1],[(56,*blocks[0][1:])]+blocks[1:], [(*blocks[0][:3],bytes(32),blocks[0][-1])]+blocks[1:]):
            with self.assertRaises(ValueError):a.audit_blocks(bad,total,total,allow_ghe6=True)


if __name__=='__main__':unittest.main()
