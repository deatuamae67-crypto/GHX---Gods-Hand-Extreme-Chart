import hashlib
import unittest
import adaptive_explicit_pages_research as p
import explicit_compression_cache as c
import explicit_id_audit_research as a
import explicit_occurrence_conformance as occurrence
import extended_explicit_id_research as x
from test_explicit_id_profile import fixture


class CompressionCacheTests(unittest.TestCase):
    def test_bounds_and_exact_keys(self):
        calls=[]
        def compressor(raw):
            calls.append(raw)
            return 0,raw
        cache=c.CompressionCache(compressor,12,2)
        for raw in (b'a',b'bb',b'a',b'ccc',b'bb',b'0123456789',b'0123456789'):
            self.assertEqual(cache(raw),(0,raw))
            self.assertLessEqual(cache.bytes,12)
            self.assertLessEqual(len(cache.entries),2)
        self.assertEqual(cache.report()['hits'],1)
        self.assertEqual(cache.report()['misses'],6)
        self.assertEqual(cache.report()['evictions'],2)
        self.assertEqual(calls,[b'a',b'bb',b'ccc',b'bb',b'0123456789',b'0123456789'])
        self.assertLessEqual(cache.report()['peak_retained_bytes'],12)
        disabled=c.CompressionCache(compressor,0)
        disabled(b'a');disabled(b'a')
        self.assertEqual(disabled.report()['hits'],0)
        for budget in (-1,True,c.MAX_BYTES+1):
            with self.assertRaises(ValueError):c.CompressionCache(compressor,budget)
        for entries in (0,False,c.MAX_ENTRIES+1):
            with self.assertRaises(ValueError):c.CompressionCache(compressor,max_entries=entries)

    def test_byte_identical_and_every_occurrence(self):
        try: x.zstd();x.brotli()
        except RuntimeError as exc: self.skipTest(str(exc))
        for k,kind in ((1,'cycle'),(2,'cycle'),(17,'rare'),(256,'uniform')):
            raw,ids,keys=fixture(5003,k,kind);n=len(ids);digest=hashlib.sha256(raw).digest()
            for version in (3,4,5):
                before=p.choose(raw,(256,1024,4096),version=version,cache_bytes=0)
                after=p.choose(raw,(256,1024,4096),version=version)
                self.assertEqual(before[:2],after[:2])
                self.assertEqual(before[2]['trials'],after[2]['trials'])
                tag,wire,info=after;stats=info['compression_cache']
                self.assertGreater(stats['hits'],0)
                self.assertEqual(stats['requests'],before[2]['compression_cache']['misses'])
                self.assertEqual(stats['requests'],stats['hits']+stats['misses'])
                self.assertLessEqual(stats['peak_retained_bytes'],stats['byte_budget'])
                report=occurrence.compare_records(occurrence.OccurrenceScan([(tag,n,len(raw),digest,wire)],n,n,version=version),(keys[i] for i in ids))
                self.assertEqual(report['explicit_occurrences'],n)
            # Very small caches may evict or bypass, but must never change bytes.
            self.assertEqual(p.choose(raw,(256,1024),cache_bytes=64)[:2],p.choose(raw,(256,1024),cache_bytes=0)[:2])

if __name__=='__main__':unittest.main()
