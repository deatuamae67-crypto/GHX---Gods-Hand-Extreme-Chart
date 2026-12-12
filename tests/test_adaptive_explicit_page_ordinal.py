"""Complete GHXO v5 archive with an independently audited ID-page budget."""
import hashlib
from pathlib import Path
import tempfile
import unittest
import ghx
import ghx_paged as paged
import explicit_ordinal_research as e
import extended_explicit_id_research as x


class AdaptivePageOrdinal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try: x.zstd(); x.brotli()
        except RuntimeError as exc: raise unittest.SkipTest(str(exc))

    def test_budget(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/'chart.json';base=root/'base.ghx'
            notes=[b'[0,1,0]',b'[1,1,0]']*3001
            n=len(notes)
            src.write_bytes(b'{"song":{"notes":[{"sectionNotes":['+b','.join(notes)+b']}]}}')
            expected=hashlib.sha256(b''.join(ghx.RECORD.pack(0,len(note))+note for note in notes)).hexdigest()
            paged.pack(src,base,'fast',8388608,16,False,n,False,True)
            dest=root/'adaptive.ghxo'
            report=e.build(base,dest,4096,None,n,version=5,max_page_bytes=128)
            self.assertEqual(report['record_sha256'],expected)
            self.assertEqual(report['explicit_ids'],n)
            self.assertEqual(report['total_bytes'],dest.stat().st_size)
            self.assertLessEqual(report['max_raw_page_bytes'],128)
            self.assertTrue(set(report['stride_counts']) <= {256,1024})
            self.assertEqual(sum(report['stride_counts'].values()),report['blocks'])
            with e.View(dest,n) as v:
                self.assertEqual(v.audit(expected)['max_raw_page_bytes'],report['max_raw_page_bytes'])
                stats=v.audit();stats['stride_counts'].clear()
                self.assertEqual(v.audit()['stride_counts'],report['stride_counts'])
                for i in (0,255,256,1023,1024,n-1):self.assertEqual(v.record_at(i),(0,notes[i]))
            for stride,budget in ((65536,128),(None,1),(None,0)):
                bad=root/'bad.ghxo'
                with self.assertRaises(ValueError):e.build(base,bad,4096,stride,n,version=5,max_page_bytes=budget)
                self.assertFalse(bad.exists())


if __name__=='__main__':unittest.main()
