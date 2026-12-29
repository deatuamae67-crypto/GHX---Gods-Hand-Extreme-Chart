import unittest
from ghx_split_json_context import JsonContext

class JsonContextTest(unittest.TestCase):
    def test_exact_byte_consumption(self):
        data = br'{"x":[1.00,-0, "escaped \" [ ]", {"y":true}]}'
        model = JsonContext()
        for byte in data:
            model.context()
            model.update(byte)
        model.finish()
        self.assertEqual(model.position, len(data))

    def test_depth(self):
        model = JsonContext(max_depth=1)
        model.update(91)
        with self.assertRaises(ValueError):
            model.update(91)

    def test_unbalanced(self):
        for data in (b"[}", b'"unfinished', b"{"):
            model = JsonContext()
            with self.assertRaises(ValueError):
                for byte in data:
                    model.update(byte)
                model.finish()

    def test_context_inside_string(self):
        model = JsonContext()
        model.update(34)
        model.update(92)
        self.assertEqual(model.context()[2:4], (1,1))
        model.update(34)
        self.assertEqual(model.context()[2:4], (1,0))
        model.update(34)
        model.finish()
