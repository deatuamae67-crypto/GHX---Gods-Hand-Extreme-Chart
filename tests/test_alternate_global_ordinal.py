import io
import random
import unittest
import compact_global_ordinal_research as g
import alternate_deflate_research as alt
from alternate_global_ordinal_benchmark import measure


class AlternateGlobalOrdinal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:cls.lib=alt.library()
        except RuntimeError as exc:raise unittest.SkipTest(str(exc))

    def test_existing_modes(self):
        rng=random.Random(921)
        for n in (1,17,255,256):
            a=b=0;rows=[]
            for _ in range(n):
                a+=rng.randrange(3);b+=rng.randrange(16384);rows.append((a,b))
            raw=b''.join(g.ENTRY.pack(*p) for p in rows)
            before=g.encode_page(raw,tuned=True)
            after=g.encode_page(raw,tuned=True,alternate=lambda data:alt.variants(data,self.lib))
            self.assertLessEqual(len(after),len(before));self.assertEqual(g.decode_page(after,n),rows)
            if len(after)==len(before):self.assertEqual(after,before)

    def test_index_size(self):
        for counts in ([],[100000],[8192]*128,[1 if i%7 else 16384 for i in range(300)]):
            for stride in g.STRIDES:
                report=measure(counts,stride)
                self.assertLessEqual(report['alternate_bytes'],report['tuned_bytes'])

if __name__=='__main__':unittest.main()
