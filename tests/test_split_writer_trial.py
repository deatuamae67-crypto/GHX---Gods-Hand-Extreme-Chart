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

    def test_parallel_exact_bytes(self):
        words = [3, 3, 7, 0, 9, (1<<64)-1, 0]
        serial, parallel = io.BytesIO(), io.BytesIO()
        a = write_payload(serial, iter(words), block_words=2)
        b = write_payload(parallel, iter(words), block_words=2, workers=2, window=2)
        self.assertEqual(a, b)
        self.assertEqual(serial.getvalue(), parallel.getvalue())
        reader = FileWords(parallel, payload_start=0, **b)
        self.assertEqual(list(reader.iter_words()), words)

    def test_invalid_parallel_limits(self):
        for kwargs in (dict(workers=0), dict(workers=9), dict(window=0), dict(window=17)):
            with self.assertRaises(ValueError):
                write_payload(io.BytesIO(), [], **kwargs)
