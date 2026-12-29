import io
import unittest
from ghx_split_writer_trial import write_payload
from ghx_split_file_trial import FileWords

class WriterTrialTest(unittest.TestCase):
    def test_roundtrip(self):
        words=[3,3,7,0,9]
        stream=io.BytesIO(b"head")
        stream.seek(4)
        meta=write_payload(stream,iter(words),block_words=2)
        reader=FileWords(stream,payload_start=4,**meta)
        self.assertEqual([reader[i] for i in range(len(words))],words)
        damaged=bytearray(stream.getvalue())
        damaged[4]^=1
        reader=FileWords(io.BytesIO(damaged),payload_start=4,**meta)
        with self.assertRaises(ValueError):
            reader[0]

    def test_empty(self):
        stream=io.BytesIO()
        meta=write_payload(stream,[])
        reader=FileWords(stream,payload_start=0,**meta)
        self.assertEqual(meta["count"],0)
        with self.assertRaises(IndexError):
            reader[0]
