import unittest
from ghx_split_probability import AdaptiveProbability
from ghx_split_range import MaximumRangeReader

class ProbabilityTest(unittest.TestCase):
    def test_initial(self):
        model = AdaptiveProbability()
        self.assertEqual(model.probability, 32768)
        model.observe(0)
        self.assertEqual(model.estimate, 699072)
        self.assertEqual(model.observations, 1)

    def test_convergence(self):
        for bit in (0, 1):
            model = AdaptiveProbability()
            for _ in range(10000):
                model.observe(bit, 31)
                self.assertTrue(1 <= model.probability <= 65535)
            self.assertEqual(model.observations, 31)
            self.assertEqual(model.probability > 32768, bool(bit))

    def test_decode(self):
        model = AdaptiveProbability()
        reader = MaximumRangeReader(b"\xff", decision_budget=1)
        self.assertEqual(model.decode(reader), 0)
        self.assertEqual(model.observations, 1)

    def test_invalid(self):
        model = AdaptiveProbability()
        for bit, limit in ((2, 255), (0, -1), (1, 1024)):
            with self.assertRaises(ValueError):
                model.observe(bit, limit)
