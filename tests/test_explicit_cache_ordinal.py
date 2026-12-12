"""Cache-on/off complete physical GHXO identity, with source occurrence audit."""
import hashlib
from pathlib import Path
import tempfile
import unittest
import ghx
import ghx_paged as paged
import explicit_ordinal_research as explicit
import audit_explicit_ordinal as audit
import extended_explicit_id_research as codecs


class ExplicitCacheOrdinal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try: codecs.zstd(); codecs.brotli()
        except RuntimeError as exc: raise unittest.SkipTest(str(exc))

    def test_exact_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); source=root/'original.json'; base=root/'base.ghx'
            notes=[b'[0,1,0]',b'[0,1,0]',b'[2,1,0]',b'[0,1,0]']*1300
            n=len(notes)
            source.write_bytes(b'{"song":{"notes":[{"sectionNotes":['+b','.join(notes)+b']}]}}')
            expected=hashlib.sha256(b''.join(ghx.RECORD.pack(0,len(note))+note for note in notes)).hexdigest()
            paged.pack(source,base,'fast',8388608,16,False,n,False,True)
            for version in (3,4,5):
                paths=[root/f'v{version}-{budget}.ghxo' for budget in (0,4194304)]
                reports=[explicit.build(base,path,256,None,n,version=version,max_page_bytes=1024,cache_bytes=budget) for path,budget in zip(paths,(0,4194304))]
                self.assertEqual(paths[0].read_bytes(),paths[1].read_bytes())
                self.assertEqual(reports[0],reports[1])
                for path in paths:
                    with explicit.View(path,n) as view:
                        report=audit.check_occurrences(view,source,n)
                        self.assertTrue(report['source_match'])
                        self.assertEqual(report['explicit_occurrences'],n)
                        self.assertEqual(report['record_sha256'],expected)
            bad=root/'bad.ghxo'
            with self.assertRaises(ValueError):explicit.build(base,bad,cache_bytes=-1)
            self.assertFalse(bad.exists())


if __name__=='__main__':unittest.main()
