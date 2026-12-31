import unittest
from ghx_split_logistic import SQUASH, STRETCH, squash, stretch
from ghx_split_mixing import ContextMixer, SecondaryEstimator

class MixingTest(unittest.TestCase):
    def test_tables(self):
        self.assertEqual(len(SQUASH), 4096)
        self.assertEqual(len(STRETCH), 4096)
        self.assertEqual(squash(0), 32768)
        self.assertEqual(squash(32), 36843)
        self.assertEqual(squash(-32), 28693)
        self.assertEqual(tuple(sorted(SQUASH)), SQUASH)
        self.assertEqual(tuple(sorted(STRETCH)), STRETCH)
        self.assertGreater(stretch(65535), 1000)
        self.assertLessEqual(stretch(65535), 2047)

    def test_mixer(self):
        m = ContextMixer(1, 2, 8)
        self.assertEqual(m.predict(0, [1024]), 32768)
        m.observe(1)
        self.assertGreater(m.predict(0, [1024]), 32768)
        m.observe(1)
        self.assertEqual(m.predict(1, [1024]), 32768)
        m.observe(0)

    def test_secondary(self):
        m = SecondaryEstimator(2)
        baseline = m.predict(32768, 0)
        m.observe(1, 3)
        self.assertGreater(m.predict(32768, 0), baseline)
        m.observe(1, 3)
        self.assertEqual(m.predict(32768, 1), baseline)
        m.observe(0, 3)

    def test_pending(self):
        m = ContextMixer(1, 1, 8)
        with self.assertRaises(ValueError):
            m.observe(1)
        m.predict(0, [0])
        with self.assertRaises(ValueError):
            m.predict(0, [0])
