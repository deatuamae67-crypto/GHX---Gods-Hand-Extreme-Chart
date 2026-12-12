import itertools
import random
import unittest
import boundary_dp_research as d
from boundary_dp_benchmark import mixed, heterogeneous
from vocabulary_boundary_benchmark import shifted


class BoundaryDP(unittest.TestCase):
    def test_exact_dag(self):
        rng=random.Random(921)
        for n in range(2,9):
            nodes=list(range(n));costs={(a,b):rng.randrange(1,100) for a in nodes for b in nodes if a<b}
            paths=[]
            for k in range(n-1):
                for inner in itertools.combinations(nodes[1:-1],k):
                    path=(0,)+inner+(n-1,)
                    paths.append((sum(costs[a,b] for a,b in zip(path,path[1:])),len(path)-1,path))
            expected=min(paths);self.assertEqual(d.shortest(nodes,costs),(expected[0],expected[2]))
        self.assertEqual(d.shortest([0,1,2],{(0,2):2,(0,1):1,(1,2):1}),(2,(0,2)))
        with self.assertRaises(ValueError):d.shortest([0,1],{})

    def test_budget(self):
        cuts=tuple(range(1024,16*1024,1024));p=(('unsplit',()),('section',cuts),('pairs',cuts[1::2]))
        nodes,edges,required,possible=d.graph(16*1024,p,32)
        self.assertEqual(len(edges),32);self.assertGreater(possible,32)
        for _,c in p:self.assertTrue(set(zip((0,)+c,c+(16*1024,)))<=set(edges))
        for budget in (1,129,True):
            with self.assertRaises(ValueError):d.graph(16*1024,p,budget)
        with self.assertRaises(ValueError):d.graph(10000,(('unsplit',()),('bad',(9000,))))

    def test_heterogeneous(self):
        import extended_explicit_id_research as codecs
        try:codecs.zstd();codecs.brotli()
        except RuntimeError as exc:self.skipTest(str(exc))
        items=list(heterogeneous());raw=b''.join(items)
        blocks,report=d.choose(raw,len(items))
        self.assertEqual(b''.join(d.v.h.decode(b.wire,len(b.raw)) for b in blocks),raw)
        self.assertLessEqual(report['framed_bytes'],report['baseline_bytes'])
        self.assertTrue(report['complete_graph'])

    def test_actual_payloads(self):
        import extended_explicit_id_research as codecs
        try:codecs.zstd();codecs.brotli()
        except RuntimeError as exc:self.skipTest(str(exc))
        for records in (list(shifted(6000)),list(mixed())):
            raw=b''.join(records);blocks,report=d.choose(raw,len(records))
            self.assertEqual(b''.join(d.v.h.decode(b.wire,len(b.raw)) for b in blocks),raw)
            self.assertLessEqual(report['framed_bytes'],report['baseline_bytes'])
            self.assertLessEqual(report['evaluated_edges'],d.MAX_EDGES)
            self.assertEqual(sum(b.framed_bytes for b in blocks),report['framed_bytes'])
            _,baseline=d.v.choose(raw,len(records))
            self.assertEqual(baseline['framed_bytes'],report['baseline_bytes'])

if __name__=='__main__':unittest.main()
