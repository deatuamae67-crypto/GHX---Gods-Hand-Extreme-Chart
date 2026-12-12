import io
import random
import unittest
import compact_global_ordinal_research as g
from tuned_global_ordinal_benchmark import measure


class TunedGlobalOrdinal(unittest.TestCase):
    def test_exact_pages(self):
        rng=random.Random(921)
        for n in (1,2,17,255,256):
            a=b=0;rows=[]
            for i in range(n):
                a+=rng.randrange(3);b+=rng.randrange(16384);rows.append((a,b))
            for data in (rows,[(i,i*256) for i in range(n)],[(0,0)]*n):
                raw=b''.join(g.ENTRY.pack(*p) for p in data)
                old=g.encode_page(raw);new=g.encode_page(raw,tuned=True)
                self.assertEqual(g.decode_page(new,n),data)
                self.assertLessEqual(len(new),len(old))
                if len(new)==len(old):self.assertEqual(new,old)
                self.assertEqual(new,g.encode_page(raw,tuned=True))

    def test_index_size_and_inverse(self):
        for counts in ([],[100000],[8192]*128,[1 if i%7 else 16384 for i in range(300)]):
            for stride in g.STRIDES:
                report=measure(counts,stride)
                self.assertLessEqual(report['tuned_bytes'],report['standard_bytes'])

    def test_invalid_search(self):
        out=io.BytesIO()
        with self.assertRaises(ValueError):
            g.write_index(out,[],stride=256,total=0,blocks=0,source_size=60,source_hash=bytes(32),record_hash=bytes(32),compression_search='invalid')
        self.assertEqual(out.getvalue(),b'')

if __name__=='__main__':unittest.main()
