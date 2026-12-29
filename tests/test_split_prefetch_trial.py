import unittest
from unittest.mock import patch
from ghx_split_prefetch_trial import decode_blocks

class PrefetchTest(unittest.TestCase):
    def test_order_and_window(self):
        consumed=[]
        def source():
            for i in range(12):
                consumed.append(i)
                yield bytes([i])
        with patch("ghx_split_prefetch_trial.decode",side_effect=lambda b:list(b)):
            result=decode_blocks(source(),workers=2,window=3)
            self.assertEqual(next(result),[0])
            self.assertEqual(len(consumed),3)
            self.assertEqual(list(result),[[i] for i in range(1,12)])

    def test_errors(self):
        with patch("ghx_split_prefetch_trial.decode",side_effect=ValueError("bad block")):
            with self.assertRaisesRegex(ValueError,"bad block"):
                list(decode_blocks([b"x"]))
        with self.assertRaises(ValueError):
            list(decode_blocks([b"xx"],max_block_bytes=1))
        with self.assertRaises(ValueError):
            list(decode_blocks([],workers=0))

    def test_empty(self):
        self.assertEqual(list(decode_blocks([])),[])

    def test_backend_equivalence(self):
        from ghx_split_entropy_trial import encode
        expected = [[0, 1, 1], [7, 0], [(1<<64)-1]]
        blocks = [encode(words) for words in expected]
        for backend in ("serial", "thread", "process"):
            with self.subTest(backend=backend):
                self.assertEqual(list(decode_blocks(blocks, backend=backend)), expected)
        with self.assertRaises(ValueError):
            list(decode_blocks([], backend="invalid"))
