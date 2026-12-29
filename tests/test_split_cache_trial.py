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

    def test_view_release_and_backing(self):
        cache = WordCache(2)
        view = cache.get(1, lambda _: [5, 6])
        self.assertIsInstance(view.obj, bytes)
        view.release()
        self.assertEqual(tuple(cache.get(1, lambda _: [99])), (5, 6))
        oversized = cache.get(2, lambda _: [1, 2, 3])
        self.assertTrue(oversized.readonly)
        self.assertIsInstance(oversized.obj, bytes)
