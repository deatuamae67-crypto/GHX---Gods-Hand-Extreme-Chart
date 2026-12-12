"""Verify complete physical v3/v4/v5 archives and version segregation."""
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import ghx
import ghx_paged as paged
import explicit_ordinal_research as e
import integrated_entropy_ordinal_research as r
import compact_explicit_header_research as h
import extended_explicit_id_research as x


class CompactHeaderOrdinal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try: x.zstd(); x.brotli()
        except RuntimeError as exc: raise unittest.SkipTest(str(exc))

    def test_physical_versions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/'chart.json';base=root/'base.ghx'
            notes=[b'[0,1,0]',b'[1,1,0]']*3001
            n=len(notes)
            src.write_bytes(b'{"song":{"notes":[{"sectionNotes":['+b','.join(notes)+b']}]}}')
            expected=hashlib.sha256(b''.join(ghx.RECORD.pack(0,len(note))+note for note in notes)).hexdigest()
            paged.pack(src,base,'fast',8388608,16,False,n,False,True)
            reports={}
            for version in (3,4,5):
                path=root/f'v{version}.ghxo'
                report=e.build(base,path,4096,4096,n,version=version);reports[version]=report
                self.assertEqual(report['record_sha256'],expected)
                self.assertEqual(report['explicit_ids'],n)
                self.assertEqual(report['logical_id_bits'],n)
                self.assertEqual(report['total_bytes'],path.stat().st_size)
                self.assertEqual(report['payload_bytes'],sum(report[k] for k in ('header_bytes','dictionary_bytes','directory_bytes','stored_page_bytes')))
                with patch.object(h,'decode',side_effect=AssertionError('raw expansion')):
                    with e.View(path,n) as v:
                        self.assertEqual(v.version,version)
                        self.assertEqual(v.audit(expected)['record_sha256'],expected)
                        for i in (0,255,256,4095,4096,n-1):self.assertEqual(v.record_at(i),(0,notes[i]))
            self.assertEqual(reports[5]['tag_counts'],{56:1})
            self.assertLess(reports[5]['header_bytes'],reports[4]['header_bytes'])
            self.assertLess(reports[5]['payload_bytes'],reports[4]['payload_bytes'])
            path=root/'v5.ghxo';a,b=r.extent(path);wire=path.read_bytes()
            for version in (2,3,4):
                bad=root/'bad.ghxo'
                bad.write_bytes(wire[:-r.TRAILER.size]+r.TRAILER.pack(b'GHXO',version,a,b))
                with self.assertRaises(ValueError):r.View(bad,n)

if __name__=='__main__':unittest.main()
