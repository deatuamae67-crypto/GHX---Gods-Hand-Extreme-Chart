import hashlib
from pathlib import Path
import random
import tempfile
import unittest
from unittest.mock import patch
import ghx
import ghx_paged as paged
import integrated_entropy_ordinal_research as r
import compact_entropy_index_research as compact
import adaptive_entropy_index_research as adaptive
import indexed_multisymbol_entropy_research as multi
import higher_order_entropy_research as higher
import wide_entropy_research as wide
import compact_wide_index_research as wide_index
import wide_context_entropy_research as sparse
import small_sparse_entropy_research as small
from higher_order_entropy_benchmark import debruijn

class IntegratedEntropyOrdinal(unittest.TestCase):
    def test_physical_archive_and_lookup_without_expansion(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/"src.json";base=root/"base.ghx";dest=root/"indexed.ghx"
            notes=[b"[0,1,0]" if i%97 else b"[1,1,0]" for i in range(6000)]
            src.write_bytes(b'{"song":{"notes":[{"sectionNotes":['+b",".join(notes)+b']}]}}')
            expected=hashlib.sha256(b"".join(ghx.RECORD.pack(0,len(n))+n for n in notes)).hexdigest()
            paged.pack(src,base,"fast",65536,16,False,len(notes),False,True)
            original=base.read_bytes()
            report=r.build(base,dest,256,256,len(notes),True)
            self.assertEqual(report["record_sha256"],expected)
            self.assertEqual(report["indexed_notes"],len(notes))
            self.assertEqual(report["total_bytes"],dest.stat().st_size)
            rng=random.Random(921)
            with r.View(dest,len(notes)) as view:
                # The verified reader must not expand the raw note block
                # or invoke full entropy verification during a query.
                with patch.object(view.reader,"decode_payload",side_effect=AssertionError("raw expansion")), \
                     patch.object(compact.View,"verify",side_effect=AssertionError("full entropy verification")), \
                     patch.object(adaptive.View,"verify",side_effect=AssertionError("full entropy verification")):
                    for i in [0,len(notes)-1,255,256]+[rng.randrange(len(notes)) for _ in range(100)]:
                        self.assertEqual(view.record_at(i),(0,notes[i]))
                    self.assertIsNone(view.cached)
            self.assertEqual(base.read_bytes(),original)
            broken=root/"broken.ghx";wire=dest.read_bytes()
            for data in (wire[:-1],wire+b"\0",wire[:8]+bytes([wire[8]^1])+wire[9:]):
                broken.write_bytes(data)
                with self.assertRaises((ValueError,EOFError)):r.View(broken,len(notes))
            with self.assertRaises(ValueError):r.View(dest,len(notes)-1)
    def test_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/"src.json";base=root/"base.ghx";dest=root/"indexed.ghx"
            notes=[b"[%d,1,0]"%i for i in range(4097)]
            src.write_bytes(b'{"song":{"notes":[{"sectionNotes":['+b",".join(notes)+b']}]}}')
            paged.pack(src,base,"fast",8388608,16,False,len(notes),False,True)
            report=r.build(base,dest,256,256,len(notes),True)
            self.assertEqual(report["indexed_blocks"],0)
            with r.View(dest,len(notes)) as view:
                self.assertEqual(view.record_at(len(notes)-1),(0,notes[-1]))
                self.assertIsNotNone(view.cached)
    def test_multisymbol_indexed_query(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/"src.json";base=root/"base.ghx";dest=root/"indexed.ghx"
            notes=[b'[123456789,1,0,"common metadata '+str(i%17).encode()+b'"]' for i in range(6000)]
            src.write_bytes(b'{"song":{"notes":[{"sectionNotes":['+b",".join(notes)+b']}]}}')
            expected=hashlib.sha256(b"".join(ghx.RECORD.pack(0,len(n))+n for n in notes)).hexdigest()
            paged.pack(src,base,"fast",65536,16,False,len(notes),False,True)
            report=r.build(base,dest,256,256,len(notes),True)
            self.assertEqual(report["indexed_notes"],len(notes))
            self.assertEqual(report["record_sha256"],expected)
            with r.View(dest,len(notes)) as view:
                self.assertTrue(all(view.reader.block_payload(i)[0] in (47,48,53) for i in range(view.blocks)))
                with patch.object(view.reader,"decode_payload",side_effect=AssertionError("raw expansion")), \
                     patch.object(multi.View,"verify",side_effect=AssertionError("full entropy verification")), \
                     patch.object(higher.View,"verify",side_effect=AssertionError("full higher-order verification")):
                    for i in (0,255,256,4095,4096,len(notes)-1):
                        self.assertEqual(view.record_at(i),(0,notes[i]))
                    self.assertIsNone(view.cached)
    def test_higher_order_query(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/"src.json";base=root/"base.ghx";dest=root/"indexed.ghx"
            cycle=debruijn(2)
            notes=[b"[%d,1,0]"%cycle[i%len(cycle)] for i in range(6000)]
            src.write_bytes(b'{"song":{"notes":[{"sectionNotes":['+b",".join(notes)+b']}]}}')
            expected=hashlib.sha256(b"".join(ghx.RECORD.pack(0,len(n))+n for n in notes)).hexdigest()
            paged.pack(src,base,"fast",65536,16,False,len(notes),False,True)
            report=r.build(base,dest,256,256,len(notes),True)
            self.assertEqual(report["indexed_notes"],len(notes))
            self.assertEqual(report["record_sha256"],expected)
            with r.View(dest,len(notes)) as view:
                self.assertTrue(all(view.reader.block_payload(i)[0] in (48,53) for i in range(view.blocks)))
                with patch.object(view.reader,"decode_payload",side_effect=AssertionError("raw expansion")), \
                     patch.object(higher.View,"verify",side_effect=AssertionError("full entropy verification")):
                    for i in (0,255,256,4095,4096,len(notes)-1):
                        self.assertEqual(view.record_at(i),(0,notes[i]))
                    self.assertIsNone(view.cached)
    def test_wide_alphabet_query(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/"src.json";base=root/"base.ghx";dest=root/"indexed.ghx"
            notes=[b"[%d,1,0]"%(i%1024) for i in range(10000)]
            src.write_bytes(b'{"song":{"notes":[{"sectionNotes":['+b",".join(notes)+b']}]}}')
            expected=hashlib.sha256(b"".join(ghx.RECORD.pack(0,len(n))+n for n in notes)).hexdigest()
            paged.pack(src,base,"fast",8388608,16,False,len(notes),False,True)
            report=r.build(base,dest,256,256,len(notes),True)
            self.assertEqual(report["indexed_notes"],len(notes))
            self.assertEqual(report["record_sha256"],expected)
            with r.View(dest,len(notes)) as view:
                self.assertIn(view.reader.block_payload(0)[0],(49,50,51,52))
                with patch.object(view.reader,"decode_payload",side_effect=AssertionError("raw expansion")), \
                     patch.object(wide.View,"verify",side_effect=AssertionError("full wide verification")), \
                     patch.object(sparse.View,"verify",side_effect=AssertionError("full sparse verification")):
                    for i in (0,255,256,4095,4096,len(notes)-1):
                        self.assertEqual(view.record_at(i),(0,notes[i]))
                    self.assertIsNone(view.cached)
    def test_sparse_context_query(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/"src.json";base=root/"base.ghx";dest=root/"indexed.ghx"
            rng=random.Random(921);ids=list(range(257))
            while len(ids)<20000:
                group=(ids[-1]%4+1)%4
                ids.append(group+4*rng.randrange((256-group)//4+1))
            notes=[b"[%d,1,0]"%i for i in ids]
            src.write_bytes(b'{"song":{"notes":[{"sectionNotes":['+b",".join(notes)+b']}]}}')
            expected=hashlib.sha256(b"".join(ghx.RECORD.pack(0,len(n))+n for n in notes)).hexdigest()
            paged.pack(src,base,"fast",8388608,16,False,len(notes),False,True)
            report=r.build(base,dest,256,256,len(notes),True)
            self.assertEqual(report["indexed_notes"],len(notes))
            self.assertEqual(report["record_sha256"],expected)
            with r.View(dest,len(notes)) as view:
                self.assertIn(view.reader.block_payload(0)[0],(51,52))
                with patch.object(view.reader,"decode_payload",side_effect=AssertionError("raw expansion")), \
                     patch.object(sparse.View,"verify",side_effect=AssertionError("full sparse verification")):
                    for i in (0,255,256,4095,4096,len(notes)-1):
                        self.assertEqual(view.record_at(i),(0,notes[i]))
                    self.assertIsNone(view.cached)
    def test_small_sparse_query(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/"src.json";base=root/"base.ghx";dest=root/"indexed.ghx"
            notes=[b"[0,1,0]" if i%2==0 else b"[1,1,0]" for i in range(100000)]
            src.write_bytes(b'{"song":{"notes":[{"sectionNotes":['+b",".join(notes)+b']}]}}')
            expected=hashlib.sha256(b"".join(ghx.RECORD.pack(0,len(n))+n for n in notes)).hexdigest()
            paged.pack(src,base,"fast",8388608,16,False,len(notes),False,True)
            report=r.build(base,dest,4096,4096,len(notes),True)
            self.assertEqual(report["indexed_notes"],len(notes))
            self.assertEqual(report["record_sha256"],expected)
            with r.View(dest,len(notes)) as view:
                self.assertEqual(view.reader.block_payload(0)[0],53)
                with patch.object(view.reader,"decode_payload",side_effect=AssertionError("raw expansion")), \
                     patch.object(small.View,"verify",side_effect=AssertionError("full sparse verification")):
                    for i in (0,255,256,4095,4096,len(notes)-1):
                        self.assertEqual(view.record_at(i),(0,notes[i]))
                    self.assertIsNone(view.cached)
if __name__=="__main__":unittest.main()
