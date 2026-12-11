import hashlib
from pathlib import Path
import random
import tempfile
import unittest
import ghx_paged as paged
import ghx_grouped as grouped
import ordinal_index_research as old
import compressed_ordinal_index_research as r
from test_ordinal_index_research import fixture

class CompressedOrdinalIndex(unittest.TestCase):
    def test_page_modes(self):
        rng=random.Random(921)
        rows=[(0,0)]
        for i in range(255):
            a,b=rows[-1];rows.append((a+rng.randrange(32),b+rng.randrange(512)))
        raw=b"".join(r.ENTRY.pack(*pair) for pair in rows)
        self.assertEqual(r.decode_page(r.encode_page(raw),256),rows)
        delta=r.delta_body(rows)
        import zlib
        for wire in (b"\0"+raw,b"\1"+zlib.compress(raw),b"\2"+delta,b"\3"+zlib.compress(delta)):
            self.assertEqual(r.decode_page(wire,256),rows)
        affine=[(3+i*7,20+i*256) for i in range(256)]
        self.assertEqual(r.decode_page(b"\4"+r.AFFINE.pack(3,20,7,256),256),affine)
        repeated=r.encode_page(r.ENTRY.pack(0,0)*256)
        self.assertLess(len(repeated),40)
        self.assertEqual(r.decode_page(repeated,256),[(0,0)]*256)
        for bad in (b"",b"\xffx",b"\2"+b"\x80"*20,b"\4"+r.AFFINE.pack(r.LIMIT,0,1,1),
                    b"\1"+zlib.compress(b"x"*4097),b"\1"+zlib.compress(raw)+b"x"):
            with self.assertRaises(ValueError):r.decode_page(bad,256)
    def test_paged_archive_and_mutation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/"src.json";rows,digest=fixture(src,1700)
            archive=root/"base.ghx";group=root/"group.ghx"
            paged.pack(src,archive,"fast",113,16,False,len(rows),False,True)
            grouped.reframe(archive,group,(16,),len(rows),True)
            rng=random.Random(921)
            for path in (archive,group):
                before=path.read_bytes()
                for stride in old.STRIDES:
                    idx=root/"idx.ghoi";report=r.build(path,idx,stride,len(rows))
                    self.assertEqual(report["record_sha256"],digest)
                    self.assertEqual(report["index_bytes"],idx.stat().st_size)
                    baseline=root/"old.ghoi";old.build(path,baseline,stride,len(rows))
                    self.assertEqual(report["old_index_bytes"],baseline.stat().st_size)
                    with r.View(path,idx,len(rows)) as view,old.View(path,baseline,len(rows)) as ref:
                        for i in (0,len(rows)-1,*[rng.randrange(len(rows)) for _ in range(30)]):
                            self.assertEqual(view.locate(i),ref.locate(i))
                            self.assertEqual(view.record_at(i),rows[i])
                    original=idx.read_bytes()
                    # Recompute footer hash after changing the first page.
                    # Structural decoding or comparison with source must reject.
                    forged=bytearray(original[:-32]);forged[r.HEADER.size]=255
                    forged+=hashlib.sha256(forged[r.HEADER.size:]).digest()
                    for bad in (original[:-1],original+b"\0",bytes(forged)):
                        idx.write_bytes(bad)
                        with self.assertRaises(ValueError):r.View(path,idx,len(rows))
                    self.assertEqual(path.read_bytes(),before)
    def test_multiple_pages_and_empty(self):
        import io
        # Test page boundaries without generating a massive source chart.
        rows=[(i//16,i//16*4096) for i in range(517)]
        out=io.BytesIO(b"\0"*r.HEADER.size);out.seek(0,2)
        count,modes=r.write_pages(out,(r.ENTRY.pack(*pair) for pair in rows))
        self.assertEqual(count,len(rows))
        wire=out.getvalue();directory=len(wire)-32-4*8
        offsets=[r.U64.unpack_from(wire,directory+i*8)[0] for i in range(4)]
        self.assertEqual(offsets[0],r.HEADER.size);self.assertEqual(offsets[-1],directory)
        actual=[]
        for i in range(3):actual+=r.decode_page(wire[offsets[i]:offsets[i+1]],min(256,len(rows)-256*i))
        self.assertEqual(actual,rows)
        self.assertEqual(wire[-32:],hashlib.sha256(wire[r.HEADER.size:-32]).digest())
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/"empty.json";archive=root/"empty.ghx";idx=root/"empty.ghoi"
            fixture(src,0);paged.pack(src,archive,"fast",128,16,False,0,False,True)
            report=r.build(archive,idx,256,0)
            self.assertEqual(report["index_bytes"],136)
            with r.View(archive,idx,0) as v:
                self.assertEqual(v.pages,0)
                with self.assertRaises(IndexError):v.record_at(0)
if __name__=="__main__":unittest.main()
