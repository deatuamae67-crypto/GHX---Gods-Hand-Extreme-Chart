import io
import unittest
from ghx_split_container_trial import write_container,open_container,HEADER

class ContainerTest(unittest.TestCase):
    def test_roundtrip(self):
        for words in ([],[7],[0,0,9,2,2,2,2**64-1]):
            stream=io.BytesIO(b"x"*4096)
            write_container(stream,iter(words),block_words=3)
            reader=open_container(stream)
            self.assertEqual(reader.count,len(words))
            self.assertEqual([reader[i] for i in reversed(range(len(words)))],words[::-1])
            with self.assertRaises(IndexError):
                reader[len(words)]

    def test_corruption(self):
        stream=io.BytesIO()
        write_container(stream,[1,2,3],block_words=2)
        raw=stream.getvalue()
        for damaged in (raw[:-1],raw+b"x",b"BAD!"+raw[4:]):
            with self.assertRaises(ValueError):
                open_container(io.BytesIO(damaged))
        damaged=bytearray(raw)
        damaged[HEADER.size]^=1
        reader=open_container(io.BytesIO(damaged))
        with self.assertRaises(ValueError):
            reader[0]
