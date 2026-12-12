import unittest
import explicit_block_partition as p
import vocabulary_boundary_research as v
from vocabulary_boundary_benchmark import shifted
from explicit_partition_search_benchmark import phase_fixture
from explicit_block_partition_benchmark import fixture


class VocabularyBoundary(unittest.TestCase):
    def test_exact_section_and_turnover(self):
        raw=b''.join(phase_fixture(10000));offsets, choices=v.proposals(raw,10000)
        self.assertEqual(dict(choices)['section'],(2500,5000,7500))
        self.assertEqual(len(offsets),10001)
        self.assertEqual(offsets[-1],len(raw))
        raw=b''.join(shifted(10000));_, choices=v.proposals(raw,10000)
        self.assertEqual(dict(choices)['section'],())
        self.assertEqual(dict(choices)['turnover'],(5000,))
        for _,cuts in choices:
            edges=(0,)+cuts+(10000,)
            self.assertTrue(all(b-a>=v.MIN_ROWS for a,b in zip(edges,edges[1:])))
            self.assertLessEqual(len(cuts),v.MAX_CUTS)

    def test_limits_and_malformed(self):
        raw=b''.join(fixture('identical',10));self.assertEqual(v.proposals(raw,10)[1],(('unsplit',()),('section',()),('turnover',()),('section_pairs',()),('turnover_pairs',())))
        for data,rows in ((b'',0),(raw,9),(raw,11),(raw[:-1],10),(raw,True),(bytearray(raw),10),(b''.join(fixture('unique',4097)),4097)):
            with self.assertRaises(ValueError):v.proposals(data,rows)
        with self.assertRaises(ValueError):v.choose(raw,10,stride=3)

    def test_actual_payloads(self):
        import extended_explicit_id_research as codecs
        try:codecs.zstd();codecs.brotli()
        except RuntimeError as exc:self.skipTest(str(exc))
        for records in (fixture('identical',3000),phase_fixture(6000),shifted(6000)):
            items=list(records);raw=b''.join(items);blocks,report=v.choose(raw,len(items))
            self.assertEqual(b''.join(v.h.decode(b.wire,len(b.raw)) for b in blocks),raw)
            self.assertEqual(sum(b.rows for b in blocks),len(items))
            self.assertEqual(report['framed_bytes'],sum(b.framed_bytes for b in blocks))
            self.assertEqual(report['framed_bytes'],min(t['framed_bytes'] for t in report['trials']))
            self.assertEqual(report['policy'],next(t['policy'] for t in report['trials'] if t['framed_bytes']==report['framed_bytes']))

if __name__=='__main__':unittest.main()
