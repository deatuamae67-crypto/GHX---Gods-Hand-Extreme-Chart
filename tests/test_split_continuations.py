import unittest
from ghx_split_continuations import BLOCK, MAX, Continuations, split_cell
from ghx_split_range import MaximumRangeReader, MaximumRangeWriter


class ContinuationTests(unittest.TestCase):
    def test_boundaries(self):
        for size in (1, BLOCK-1, BLOCK, BLOCK+1, 2*BLOCK, MAX):
            first, extra = split_cell(size)
            self.assertTrue(1 <= first <= BLOCK)
            self.assertEqual(size, first + extra*BLOCK)
        for size in (0, -1, MAX+1, True):
            with self.assertRaises(ValueError):
                split_cell(size)

    def test_roundtrip(self):
        rows = [(63, BLOCK), (64, 5*BLOCK+3), (64, 5*BLOCK+1),
                (63, 2*BLOCK), (64, 1), (0, 2048*BLOCK)]
        total = sum(size for _, size in rows)
        budget = sum((size+BLOCK-1)//BLOCK for _, size in rows)
        def model():
            return Continuations(total, len(rows), lanes=65, decision_budget=budget)
        enc = model()
        writer = MaximumRangeWriter(decision_budget=budget)
        for lane, size in rows:
            self.assertEqual(enc.write(writer, lane, size), size)
        enc.finish()
        dec = model()
        reader = MaximumRangeReader(writer.finish(), decision_budget=budget)
        for lane, size in rows:
            self.assertEqual(dec.read(reader, lane, split_cell(size)[0]), size)
        dec.finish()
        self.assertEqual(dec.remaining, 0)

    def test_uniform_first_decisions(self):
        # One continuation and a stop in two fresh contexts: 10 -> 01xxxxxx.
        model = Continuations(BLOCK+1, 1, lanes=1, decision_budget=2)
        reader = MaximumRangeReader(bytes([64]), decision_budget=2)
        self.assertEqual(model.read(reader, 0, 1), BLOCK+1)
        model.finish()

    def test_reject(self):
        for total, cells, byte, budget in [(1,1,0,2), (2,1,255,1),
                                          (BLOCK+1,2,0,3), (MAX,1,0,1)]:
            model = Continuations(total, cells, lanes=1, decision_budget=budget)
            with self.assertRaises(ValueError):
                model.read(MaximumRangeReader(bytes([byte]), decision_budget=10), 0, 1)
            with self.assertRaises(ValueError):
                model.finish()

    def test_writer_preflight(self):
        model = Continuations(MAX, 1, lanes=1, decision_budget=100)
        writer = MaximumRangeWriter(decision_budget=100)
        with self.assertRaises(ValueError):
            model.write(writer, 0, MAX)
        self.assertEqual(writer.remaining, 100)
