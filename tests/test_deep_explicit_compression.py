import unittest
import extended_explicit_id_research as codecs
import deep_explicit_compression_research as deep
from deep_explicit_compression_benchmark import fixture


class DeepExplicitCompression(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try: codecs.zstd(); codecs.brotli()
        except RuntimeError as exc: raise unittest.SkipTest(str(exc))

    def test_existing_framing(self):
        for k,kind in ((1,'cycle'),(2,'rare'),(256,'uniform'),(1024,'rare')):
            raw=fixture(k,kind); baseline=deep.baseline_trial(raw,codecs)
            self.assertEqual(deep.inverse(baseline,len(raw),codecs),raw)
            report=deep.search(raw,codecs)
            self.assertLessEqual(report['selected_bytes'],report['baseline_bytes'])
            self.assertEqual(len(report['attempts_by_depth']),4)
            self.assertEqual(report['verified_deep'],sum(report['shrinking_by_depth'][2:]))
            self.assertEqual(report['raw_bytes'],len(raw))
            self.assertEqual(deep.search(raw,codecs,max_depth=2)['verified_deep'],0)

    def test_bounds(self):
        for raw in (b'',bytearray(b'x'),bytes(deep.MAX_BYTES+1)):
            with self.assertRaises(ValueError):deep.search(raw,codecs)
        for depth in (1,5,True):
            with self.assertRaises(ValueError):deep.search(b'x',codecs,depth)
        for trial in (deep.Trial((1,1),(100,20),b'x'),deep.Trial((7,),(100,),b'x'),
                      deep.Trial((1,2),(100,100),b'x'),deep.Trial((1,),(99,),b'x'),
                      deep.Trial((),(),b'x'),deep.Trial((1,2,3,4,5),(100,90,80,70,60),b'x')):
            with self.assertRaises(ValueError):deep.inverse(trial,100,codecs)

if __name__=='__main__':unittest.main()
