import unittest
from ghx_split_cache_trial import WordCache

class CacheTest(unittest.TestCase):
    def test_eviction(self):
        cache = WordCache(4)
        calls = []
        def load(key):
            calls.append(key)
            return [key,key]
        for key in (1,2,1,3,1,2):
            self.assertEqual(tuple(cache.get(key,load)),(key,key))
            self.assertLessEqual(cache.words,4)
        self.assertEqual(calls,[1,2,3,2])
        cache.clear()
        self.assertEqual(cache.words,0)

    def test_oversized(self):
        cache=WordCache(2)
        self.assertEqual(tuple(cache.get(0,lambda _:range(3))),(0,1,2))
        self.assertFalse(cache.entries)

    def test_compact_readonly(self):
        cache = WordCache(4)
        view = cache.get(0, lambda _: [0, (1<<64)-1])
        self.assertTrue(view.readonly)
        self.assertEqual(view.nbytes, 16)
        with self.assertRaises(TypeError):
            view[0] = 1
        self.assertEqual(cache.get(0, lambda _: [99])[1], (1<<64)-1)
