import unittest
from ghx_split_index_trial import IndexedWords

class IndexTrialTest(unittest.TestCase):
    def test_access(self):
        words = [5,5,7,0,9,9,2]
        index = IndexedWords(iter(words),block_words=3)
        self.assertEqual(len(index),len(words))
        for i in (6,0,1,5,3,2,4,4):
            self.assertEqual(index[i],words[i])
        for i in (-1,7):
            with self.assertRaises(IndexError):
                index[i]

    def test_empty_and_budget(self):
        self.assertEqual(len(IndexedWords([])),0)
        with self.assertRaises(ValueError):
            IndexedWords(range(3),block_words=1,max_blocks=2)
