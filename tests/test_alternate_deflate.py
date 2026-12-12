import random
import unittest
import extended_explicit_id_research as codecs
import alternate_deflate_research as alt
from deep_explicit_compression_benchmark import fixture


class AlternateDeflate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:cls.lib=alt.library();codecs.zstd();codecs.brotli()
        except RuntimeError as exc:raise unittest.SkipTest(str(exc))

    def test_existing_modes(self):
        raw=bytes(range(32))*512
        streams=list(alt.variants(raw,self.lib))
        self.assertEqual(len(streams),2*len(alt.LEVELS))
        for mode,level,wire in streams:
            self.assertIn(mode,(1,2));self.assertIn(level,alt.LEVELS)
            self.assertEqual(codecs.unpack(mode,wire,len(raw)),raw)

    def test_selection(self):
        for k,kind in ((1,'cycle'),(2,'rare'),(17,'rare'),(256,'uniform'),(1024,'rare')):
            raw=fixture(k,kind);best,info=alt.select(raw,codecs,self.lib)
            self.assertLessEqual(info['selected_bytes'],info['baseline_bytes'])
            self.assertEqual(codecs.unpack(best[0],best[1],len(raw)),raw)
            self.assertEqual((best,info),alt.select(raw,codecs,self.lib))

    def test_bounds(self):
        for raw in (b'',bytearray(b'x'),bytes(alt.MAX_BYTES+1)):
            with self.assertRaises(ValueError):list(alt.variants(raw,self.lib))
            with self.assertRaises(ValueError):alt.select(raw,codecs,self.lib)
        self.assertEqual(list(alt.variants(b'x',self.lib)),[])

if __name__=='__main__':unittest.main()
