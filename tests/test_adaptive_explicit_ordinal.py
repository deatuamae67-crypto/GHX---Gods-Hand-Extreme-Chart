"""Physical v3/v4 comparison and strict tag/version segregation."""
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import ghx
import ghx_paged as paged
import explicit_ordinal_research as e
import integrated_entropy_ordinal_research as r
import compact_explicit_directory_research as c
import compact_explicit_dictionary_research as d
import extended_explicit_id_research as x


class AdaptiveExplicitOrdinal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try: x.zstd(); x.brotli()
        except RuntimeError as exc: raise unittest.SkipTest(str(exc))

    def test_physical_pair(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/'chart.json';base=root/'base.ghx'
            old=root/'v3.ghxo';new=root/'v4.ghxo';bad=root/'bad.ghxo'
            n=5003;note=b'[0,1,0]'
            src.write_bytes(b'{"song":{"notes":[{"sectionNotes":['+b','.join([note]*n)+b']}]}}')
            expected=hashlib.sha256((ghx.RECORD.pack(0,len(note))+note)*n).hexdigest()
            paged.pack(src,base,'fast',8388608,16,False,n,False,True)
            before=e.build(base,old,4096,4096,n)
            after=e.build(base,new,4096,4096,n,version=4)
            self.assertEqual(before['version'],3);self.assertEqual(after['version'],4)
            self.assertEqual(before['tag_counts'],{54:1});self.assertEqual(after['tag_counts'],{55:1})
            self.assertLess(after['payload_bytes'],before['payload_bytes'])
            for report,path in ((before,old),(after,new)):
                self.assertEqual(report['total_bytes'],path.stat().st_size)
                self.assertEqual(report['record_sha256'],expected)
                self.assertEqual(report['explicit_ids'],n)
                self.assertEqual(report['logical_id_bits'],n)
            with patch.object(c,'decode',side_effect=AssertionError('raw expansion')), \
                 patch.object(d,'decode',side_effect=AssertionError('raw expansion')):
                with e.View(old,n) as v3,e.View(new,n) as v4:
                    self.assertEqual(v4.audit(expected),{k:v for k,v in after.items() if k not in ('notes','source_bytes')})
                    report=v4.audit();report['tag_counts'].clear()
                    self.assertEqual(v4.audit()['tag_counts'],{55:1})
                    for i in (0,255,256,4095,4096,n-1):
                        self.assertEqual(v3.record_at(i),v4.record_at(i))
                        self.assertEqual(v4.record_at(i),(0,note))
            a,b=r.extent(new);wire=new.read_bytes()
            for version in (2,3):
                bad.write_bytes(wire[:-r.TRAILER.size]+r.TRAILER.pack(b'GHXO',version,a,b))
                with self.assertRaises(ValueError):r.View(bad,n)
            with self.assertRaises(ValueError):e.View(new,n-1)

if __name__=='__main__':unittest.main()
