import random
import unittest
from unittest.mock import patch
import extended_explicit_id_research as codecs
import tuned_explicit_compression as tuned


class TunedExplicitCompression(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try: codecs.zstd(); codecs.brotli()
        except RuntimeError as exc: raise unittest.SkipTest(str(exc))

    def test_existing_modes(self):
        raw = (b'\x00'*79+b'\x19\x33\x00\x01')*100
        for mode in codecs.CODECS:
            count = 0
            for body in tuned.variants(mode, raw, codecs):
                if len(body) < len(raw):
                    self.assertEqual(codecs.unpack(mode,body,len(raw)),raw)
                    count += 1
            self.assertGreater(count,1)

    def test_selection(self):
        rng = random.Random(921)
        sparse = bytes(rng.randrange(256) if rng.randrange(100)==0 else 0 for _ in range(8192))
        for raw in (bytes(8192), b'\xaa'*8192, sparse, rng.randbytes(8192), b'x'):
            old = codecs.stored(raw); new = tuned.select(raw,codecs)
            self.assertLessEqual(len(new[1]),len(old[1]))
            self.assertEqual(codecs.unpack(new[0],new[1],len(raw)),raw)
            if len(new[1]) == len(old[1]): self.assertEqual(new,old)
            self.assertEqual(new,tuned.select(raw,codecs))

    def test_budget(self):
        raw = bytes(tuned.MAX_TUNED_BYTES+1)
        with patch.object(tuned,'variants',side_effect=AssertionError('oversize search')):
            self.assertEqual(tuned.select(raw,codecs),codecs.stored(raw))
        for raw in (b'',bytearray(b'x'),bytes((8<<20)+1)):
            with self.assertRaises(ValueError):tuned.select(raw,codecs)

if __name__ == '__main__': unittest.main()
