import unittest
import joint_boundary_page_research as j
from explicit_block_partition_benchmark import fixture
from vocabulary_boundary_benchmark import shifted


class JointBoundaryPage(unittest.TestCase):
    def test_strides_and_bounds(self):
        self.assertEqual(j.strides_for(100000,12,384),(256,))
        self.assertEqual(j.strides_for(20000,8,4096),(4096,))
        self.assertEqual(j.strides_for(20000,8,98304),(4096,16384,65536))
        self.assertEqual(j.strides_for(100,8,4096),(65536,))
        for args in ((0,1,4096),(1,0,4096),(1,13,4096),(1,1,383),(1,1,98305),(1,1,True)):
            with self.assertRaises(ValueError):j.strides_for(*args)

    def test_exact_payloads(self):
        import extended_explicit_id_research as codecs
        try:codecs.zstd();codecs.brotli()
        except RuntimeError as exc:self.skipTest(str(exc))
        for records in (fixture('uniform',5003),shifted(6000)):
            items=list(records);raw=b''.join(items)
            for cap in (4096,384):
                blocks,report=j.choose(raw,len(items),max_page_bytes=cap)
                self.assertEqual(b''.join(j.v.h.decode(b.wire,len(b.raw)) for b in blocks),raw)
                self.assertEqual(sum(b.rows for b in blocks),len(items))
                self.assertLessEqual(report['framed_bytes'],report['fixed_bytes'])
                self.assertLessEqual(report['max_page_bytes'],cap)
                self.assertEqual(sum(b.framed_bytes for b in blocks),report['framed_bytes'])
                for b,s in zip(blocks,report['selected']):
                    view=j.v.h.View(b.wire,len(b.raw));view.verify()
                    self.assertEqual(view.stride,s['stride'])
                    self.assertEqual(max(len(view.page(i)) for i in range(view.pages)),s['max_page_bytes'])

    def test_invalid(self):
        raw=b''.join(fixture('identical',10))
        for cap in (383,98305,True):
            with self.assertRaises(ValueError):j.choose(raw,10,max_page_bytes=cap)
        for bad,n in ((raw[:-1],10),(raw,9),(b'',0)):
            with self.assertRaises(ValueError):j.choose(bad,n)

if __name__=='__main__':unittest.main()
