"""Validate exact occurrence preservation under the optional encoder search."""
import hashlib
import unittest
import adaptive_explicit_pages_research as pages
import explicit_occurrence_conformance as occurrence
import extended_explicit_id_research as codecs
from test_explicit_id_profile import fixture


class TunedExplicitProfile(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try: codecs.zstd(); codecs.brotli()
        except RuntimeError as exc: raise unittest.SkipTest(str(exc))

    def test_exact_profiles(self):
        for k,kind in ((1,'cycle'),(2,'rare'),(17,'rare'),(256,'uniform')):
            raw,ids,keys=fixture(5003,k,kind);n=len(ids)
            digest=hashlib.sha256(raw).digest()
            for version in (3,4,5):
                old=pages.choose(raw,(4096,65536),version=version)
                tag,wire,info=pages.choose(raw,(4096,65536),version=version,compression_search='tuned')
                self.assertLessEqual(len(wire),len(old[1]))
                self.assertEqual(info['compression_search'],'tuned')
                self.assertEqual(info['explicit_ids'],n)
                report=occurrence.compare_records(occurrence.OccurrenceScan([(tag,n,len(raw),digest,wire)],n,n,version=version),(keys[i] for i in ids))
                self.assertEqual(report['explicit_occurrences'],n)
            with self.assertRaises(ValueError):pages.choose(raw,compression_search='unknown')


if __name__=='__main__':unittest.main()
