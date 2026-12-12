import hashlib
import unittest
import adaptive_explicit_pages_research as p
import explicit_id_audit_research as a
import compact_explicit_header_research as h
import explicit_id_profile_research as e
import extended_explicit_id_research as x
from test_explicit_id_profile import fixture


class AdaptiveExplicitPages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try: x.zstd(); x.brotli()
        except RuntimeError as exc: raise unittest.SkipTest(str(exc))

    def test_exact_selection(self):
        for k,kind in ((1,'cycle'),(2,'rare'),(256,'uniform'),(4096,'rare')):
            raw,ids,keys=fixture(5003,k,kind); digest=hashlib.sha256(raw).digest()
            for version in (3,4,5):
                tag,wire,meta=p.choose(raw,(4096,16384,65536),version=version)
                rank=lambda t:(t['payload_bytes'],t['max_raw_page_bytes'],t['stride'],t['tag'])
                self.assertEqual(rank(meta),min(map(rank,meta['trials'])))
                self.assertEqual(len(meta['trials']),3)
                v=a.view_for(tag,wire,len(raw),allow_ghe5=version>=4,allow_ghe6=version==5)
                self.assertEqual(v.verify(digest),digest)
                self.assertEqual(e.decode_view(v),raw)
                for i in (0,255,256,4095,4096,len(ids)-1):
                    self.assertEqual(v.record_at(i),keys[ids[i]])
                self.assertEqual(meta['explicit_ids'],len(ids))
                for page in range(v.pages):
                    self.assertLessEqual(len(v.page(page)),meta['max_raw_page_bytes'])
            tag,wire,meta=p.choose(raw,(65536,4096,16384),version=5)
            self.assertEqual((tag,wire),p.choose(raw,(4096,16384,65536),version=5)[:2])

    def test_budget_and_invalid(self):
        raw,ids,keys=fixture(5003,256,'uniform')
        tag,wire,meta=p.choose(raw,p.STRIDES,max_page_bytes=1024)
        self.assertEqual({t['stride'] for t in meta['trials']},{256,1024})
        self.assertLessEqual(meta['max_raw_page_bytes'],1024)
        self.assertEqual(h.decode(wire,len(raw)),raw)
        report=a.audit_blocks([(tag,len(ids),len(raw),hashlib.sha256(raw).digest(),wire)],len(ids),len(ids),allow_ghe6=True)
        self.assertEqual(report['stride_counts'],{meta['stride']:1})
        self.assertEqual(report['max_raw_page_bytes'],meta['max_raw_page_bytes'])
        for args in (dict(max_page_bytes=255),dict(max_page_bytes=0),dict(max_page_bytes=p.MAX_PAGE_BYTES+1),dict(version=6),dict(strides=()),dict(strides=(256,256)),dict(strides=(512,)),dict(strides=(256.0,))):
            with self.assertRaises(ValueError):p.choose(raw,**args)
        for bad in (b'',raw[:-1],bytes(8)):
            with self.assertRaises(ValueError):p.choose(bad)
        wide,_,_=fixture(4097,4097,'cycle')
        with self.assertRaises(ValueError):p.choose(wide)
        # Short block can fit a budget below its nominal stride size.
        tiny,_,_=fixture(3,3,'cycle')
        _,_,meta=p.choose(tiny,p.STRIDES,max_page_bytes=1)
        self.assertEqual(meta['stride'],256)
        self.assertEqual(meta['max_raw_page_bytes'],1)


if __name__=='__main__':unittest.main()
