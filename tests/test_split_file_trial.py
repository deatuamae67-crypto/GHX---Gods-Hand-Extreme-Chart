import io
import unittest
from ghx_split_entropy_trial import encode
from ghx_split_offset_trial import pack_offsets
from ghx_split_file_trial import FileWords

class FileTrialTest(unittest.TestCase):
    def test_seek(self):
        blocks=[encode([3,3]),encode([7,0]),encode([9])]
        payload=b"".join(blocks)
        directory=pack_offsets(map(len,blocks))
        options=dict(payload_start=4,payload_bytes=len(payload),count=5,block_words=2)
        reader=FileWords(io.BytesIO(b"head"+payload),directory,**options)
        self.assertEqual([reader[i] for i in (4,0,3,1,2)],[9,3,0,3,7])
        with self.assertRaises(ValueError):
            FileWords(io.BytesIO(b"head"+payload[:-1]),directory,**options)
        with self.assertRaises(IndexError):
            reader[5]
