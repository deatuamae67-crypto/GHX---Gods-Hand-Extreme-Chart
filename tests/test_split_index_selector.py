import io
import unittest
from ghx_split_index_selector import encode_directory,open_directory
from ghx_split_offset_trial import pack_offsets
from ghx_split_compact_offsets import encode_offsets as compact
from ghx_split_elias_trial import encode_offsets as elias
from ghx_split_container_trial import HEADER,open_container
from ghx_split_writer_trial import write_payload

class SelectorTest(unittest.TestCase):
    def test_selection(self):
        for lengths in ([],[1],[1]*100,[1000]*100,[1,2**64-2]):
            data=encode_directory(iter(lengths))
            self.assertEqual(len(data),1+min(len(f(lengths)) for f in (pack_offsets,compact,elias)))
            reader=open_directory(data,sum(lengths))
            self.assertEqual([reader.span(i)[1] for i in range(reader.count)],lengths)
        with self.assertRaises(ValueError):
            open_directory(b"\xff",0)

    def test_legacy(self):
        stream=io.BytesIO()
        stream.write(bytes(HEADER.size))
        meta=write_payload(stream,[5,5,9],block_words=2)
        stream.write(meta["directory"]+meta["digests"])
        stream.seek(0)
        stream.write(HEADER.pack(b"GXT1",2,3,meta["payload_bytes"],len(meta["directory"])))
        reader=open_container(stream)
        self.assertEqual([reader[i] for i in range(3)],[5,5,9])
