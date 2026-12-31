import io
import unittest
from ghx_split_writer_trial import write_payload
from ghx_split_file_trial import FileWords

class ScanTest(unittest.TestCase):
    def test_scan(self):
        for words in ([],[7],[1,1,3,0,2**64-1,5,5]):
            stream=io.BytesIO()
            meta=write_payload(stream,words,block_words=2)
            reader=FileWords(stream,meta["directory"],payload_start=0,
                payload_bytes=meta["payload_bytes"],count=len(words),
                block_words=2,digests=meta["digests"])
            for workers in (1,2,4):
                self.assertEqual(list(reader.iter_words(workers=workers,window=2)),words)
            self.assertEqual([reader[i] for i in reversed(range(len(words)))],words[::-1])

    def test_corruption(self):
        stream=io.BytesIO()
        meta=write_payload(stream,[1,2,3],block_words=2)
        stream.seek(0)
        first=stream.read(1)
        stream.seek(0)
        stream.write(bytes([first[0]^1]))
        reader=FileWords(stream,meta["directory"],payload_start=0,
            payload_bytes=meta["payload_bytes"],count=3,block_words=2,
            digests=meta["digests"])
        with self.assertRaises(ValueError):
            list(reader.iter_words())
