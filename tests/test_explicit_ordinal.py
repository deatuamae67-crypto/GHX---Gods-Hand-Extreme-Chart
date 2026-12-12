import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import ghx
import ghx_paged as paged
import explicit_ordinal_research as e
import integrated_entropy_ordinal_research as r
import compact_explicit_directory_research as explicit
import extended_explicit_id_research as codecs


class ExplicitOrdinal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            codecs.zstd();codecs.brotli()
        except RuntimeError as exc:
            raise unittest.SkipTest(str(exc))

    def test_chunks(self):
        notes=[b"[%d,1,0]"%i for i in range(4097)]
        raw=b"".join(ghx.RECORD.pack(0,len(n))+n for n in notes)
        pieces=list(e.chunks(raw))
        self.assertEqual([n for _,n in pieces],[4096,1])
        self.assertEqual(b"".join(p for p,_ in pieces),raw)
        # Exact byte extent boundary independent of alphabet size.
        note=b'[0,1,0,"'+b'x'*900000+b'"]'
        record=ghx.RECORD.pack(0,len(note))+note
        raw=record*8
        pieces=list(e.chunks(raw))
        self.assertEqual([n for _,n in pieces],[4,4])
        self.assertEqual(b"".join(p for p,_ in pieces),raw)
        for bad in (b"",raw[:-1],b'\0'*8):
            with self.assertRaises((ValueError,EOFError)):list(e.chunks(bad))

    def test_physical_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/"chart.json";base=root/"base.ghx";dest=root/"explicit.ghxo"
            notes=[b"[%d,1,0]"%i for i in range(4097)]
            sections=(notes,[b"[0,1,0]",b"[1,1,0]"]*100)
            src.write_bytes(b'{"song":{"notes":['+b','.join(b'{"sectionNotes":['+b','.join(s)+b']}' for s in sections)+b']}}')
            expected=[(section,n) for section,s in enumerate(sections) for n in s]
            digest=hashlib.sha256(b"".join(ghx.RECORD.pack(section,len(n))+n for section,n in expected)).hexdigest()
            n=len(expected)
            paged.pack(src,base,"fast",8388608,16,False,n,False,True)
            original=hashlib.sha256(base.read_bytes()).digest()
            report=e.build(base,dest,256,256,n)
            self.assertEqual(report["explicit_ids"],n)
            self.assertGreaterEqual(report["blocks"],2)
            self.assertGreaterEqual(report["logical_id_bits"],n)
            self.assertEqual(report["record_sha256"],digest)
            self.assertEqual(report["total_bytes"],dest.stat().st_size)
            with patch.object(explicit,"decode",side_effect=AssertionError("full block expansion")):
                view=e.View(dest,n)
            with view:
                self.assertEqual(view.version,3)
                accounting=view.audit(digest)
                self.assertTrue(accounting["trusted_digest_matched"])
                self.assertFalse(view.audit()["trusted_digest_matched"])
                self.assertEqual(accounting["actual_notes"],n)
                self.assertEqual(accounting["explicit_ids"],n)
                self.assertEqual(accounting["width_counts"],{12:4096,2:201})
                self.assertEqual(accounting["total_bytes"],dest.stat().st_size)
                self.assertEqual(accounting["total_bytes"],accounting["payload_bytes"]+
                    accounting["prefix_framing_bytes"]+accounting["index_bytes"]+accounting["trailer_bytes"])
                with self.assertRaises(ValueError):view.audit("00"*32)
                accounting["width_counts"].clear()
                self.assertEqual(view.audit()["width_counts"],{12:4096,2:201})
                for j in range(view.blocks):
                    tag,count,size,_,payload=view.reader.block_payload(j)
                    self.assertEqual(tag,e.TAG)
                    local=explicit.View(payload,size)
                    self.assertEqual(local.rows,count)
                    self.assertGreaterEqual(local.width,1)
                with patch.object(view.reader,"decode_payload",side_effect=AssertionError("fallback")), \
                     patch.object(explicit.View,"verify",side_effect=AssertionError("full block verification")):
                    for i in (0,255,256,4095,4096,4097,n-1):
                        self.assertEqual(view.record_at(i),expected[i])
                    self.assertIsNone(view.cached)
            self.assertEqual(hashlib.sha256(base.read_bytes()).digest(),original)
            with self.assertRaises(ValueError):e.View(dest,n-1)
            with self.assertRaises(ValueError):e.build(base,dest,256,256,n)
            data=dest.read_bytes();bad=root/"bad"
            a,index=r.extent(dest)
            forged=data[:-r.TRAILER.size]+r.TRAILER.pack(b"GHXO",2,a,index)
            for invalid in (data[:-1],data+b"x",forged):
                bad.write_bytes(invalid)
                with self.assertRaises((ValueError,EOFError)):r.View(bad,n)
            # Relabeling an entropy-only v2 archive as v3 must also fail.
            old=root/"entropy.ghxo"
            r.build(base,old,256,256,n)
            with self.assertRaises(ValueError):e.View(old,n)
            a,index=r.extent(old)
            bad.write_bytes(old.read_bytes()[:-r.TRAILER.size]+r.TRAILER.pack(b"GHXO",3,a,index))
            with self.assertRaises((ValueError,EOFError)):r.View(bad,n)


if __name__=="__main__":unittest.main()
