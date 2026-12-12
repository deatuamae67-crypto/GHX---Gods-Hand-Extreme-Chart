import unittest
import explicit_partition_search as s
from explicit_partition_search_benchmark import measure
from explicit_block_partition_benchmark import fixture


class PartitionSearch(unittest.TestCase):
    def test_grid(self):
        self.assertEqual(s.policies(s.GRID), s.GRID)
        self.assertEqual(len(s.GRID), 8)
        self.assertEqual(s.GRID[0].settings(), dict(merge_source_blocks=False, raw_target=4 << 20, key_limit=4096))
        for bad in ((), (s.DEFAULT[1],), (s.DEFAULT[0],)*2, s.GRID+(s.Policy(True,keys=1),), ('bad',)):
            with self.assertRaises(ValueError): s.policies(bad)
        for args in ((1,9,1), (False,8,1), (True,5<<20,1), (True,9,0), (True,9,True)):
            with self.assertRaises(ValueError): s.Policy(*args)

    def test_winner(self):
        self.assertEqual(s.winner([100,80,80,90]), 1)
        self.assertEqual(s.winner([1,1]), 0)
        for sizes in ([], [1,True], [1,-1], [1.0], [1]*9):
            with self.assertRaises(ValueError): s.winner(sizes)

    def test_actual_payloads(self):
        import extended_explicit_id_research as codecs
        try: codecs.zstd(); codecs.brotli()
        except RuntimeError as exc: self.skipTest(str(exc))
        for kind in ('identical','unique','uniform'):
            records=list(fixture(kind, 1503))
            r=measure(records, span=256, search=s.DEFAULT+(s.Policy(True,keys=256),))
            for item in r['trials']:
                self.assertEqual(item['notes'],len(records))
                self.assertEqual(item['framed_bytes'],item['payload_bytes']+item['header_bytes'])
                self.assertEqual(item['record_sha256'],r['trials'][0]['record_sha256'])
            self.assertEqual(r['selected'],s.winner([item['framed_bytes'] for item in r['trials']]))
            self.assertGreaterEqual(r['saved_bytes'],0)


if __name__=='__main__': unittest.main()
