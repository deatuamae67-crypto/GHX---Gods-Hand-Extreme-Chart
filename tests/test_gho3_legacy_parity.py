"""Compare the reproduced GHO2 baseline against the actual repository writer."""
import io
import random
import unittest
import compressed_ordinal_index_research as old
import compact_global_ordinal_research as g
from compact_global_ordinal_benchmark import points, measure


class GHO2Parity(unittest.TestCase):
    def test_existing_writer(self):
        rng=random.Random(921)
        for counts in ([],[100000],[8192]*128,[rng.randrange(1,16384) for _ in range(300)]):
            for stride in g.STRIDES:
                source_size=64+100*len(counts)
                raw=list(points(counts,stride))
                out=io.BytesIO()
                out.write(old.HEADER.pack(old.MAGIC,stride,sum(counts),len(counts),source_size,bytes(32),bytes(32)))
                count,_=old.write_pages(out,iter(raw))
                self.assertEqual(count,len(raw))
                self.assertEqual(len(out.getvalue()),measure(counts,stride)['gho2_bytes'])
                for i in range(0,len(raw),256):
                    page=b''.join(raw[i:i+256])
                    self.assertEqual(old.encode_page(page),g.encode_page(page,compact=False))

if __name__=='__main__':unittest.main()
