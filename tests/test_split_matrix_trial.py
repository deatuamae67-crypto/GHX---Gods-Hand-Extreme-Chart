import unittest
from fractions import Fraction as F
from ghx_split_matrix_trial import Note, Tempo, encode, decode


class MatrixTests(unittest.TestCase):
    def setUp(self):
        self.t = Tempo([(0,120), (1000,180), (2000,90)])

    def test_requested_matrix(self):
        rows = [(0,9),(500,2),(1000,8),(1200,8),(1500,2),(2000,7)]
        notes = [Note(ms,lane,0,0,0) for ms,mask in rows
                 for lane in range(4) if mask & (8 >> lane)]
        blocks = list(encode(notes,self.t))
        self.assertEqual([list(b.masks) for b in blocks], [[9,2],[8,8,2],[7]])
        self.assertEqual(list(decode(blocks,self.t)),notes)

    def test_exact_time_and_sustains(self):
        for ms in [-2,0,F(999999,1000),1000,F(4000,3),2000,5000]:
            self.assertEqual(self.t.timestamp(self.t.beat(ms)),ms)
        self.assertEqual(self.t.beats,[0,2,5])
        self.assertEqual(self.t.beat(1500)-self.t.beat(500),F(5,2))

    def test_duplicates_and_empty_segment(self):
        a = Note(500,3,2000,1,7)
        notes = [a,a,Note(500,0,0,2,1),Note(2000,0,0,3,2),a]
        for limit in [1,2,4096]:
            blocks = list(encode(notes,self.t,max_rows=limit))
            self.assertEqual(list(decode(blocks,self.t)),notes)
            self.assertTrue(all(len(b.masks)<=limit for b in blocks))

    def test_invalid(self):
        b = next(encode([Note(1000,1,1,0,0)],self.t))
        for bad in [b._replace(segment=0),b._replace(masks=b'\x10'),b._replace(kinds=())]:
            with self.assertRaises(ValueError):
                list(decode([bad],self.t))

    def test_wide(self):
        for lanes in (1, 4, 9, 32, 64, 2048):
            notes = [Note(1000, lane, 0, 0, 0) for lane in (0, lanes-1, lanes-1)]
            blocks = list(encode(notes, self.t, lanes=lanes))
            self.assertEqual(list(decode(blocks, self.t, lanes=lanes)), notes)
