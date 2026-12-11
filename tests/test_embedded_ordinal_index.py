import hashlib
from pathlib import Path
import random
import tempfile
import unittest
import ghx_paged as paged
import ghx_grouped as grouped
import embedded_ordinal_index_research as r
import compressed_ordinal_index_research as c
from test_ordinal_index_research import fixture

class EmbeddedOrdinalIndex(unittest.TestCase):
    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/"src.json";rows,digest=fixture(src,1700)
            base=root/"base.ghx";group=root/"group.ghx"
            paged.pack(src,base,"fast",113,16,False,len(rows),False,True)
            grouped.reframe(base,group,(16,),len(rows),True)
            rng=random.Random(921)
            for archive in (base,group):
                before=archive.read_bytes()
                for stride in (256,4096):
                    embedded=root/"embedded.ghx";extracted=root/"extracted.ghx"
                    report=r.embed(archive,embedded,stride,len(rows))
                    self.assertEqual(report["record_sha256"],digest)
                    self.assertEqual(report["embedded_bytes"],embedded.stat().st_size)
                    a,n=r.extent(embedded)
                    self.assertEqual(a,len(before))
                    self.assertEqual(n,report["index_bytes"])
                    self.assertEqual(embedded.read_bytes()[:a],before)
                    with r.View(embedded,len(rows)) as view:
                        for i in (0,len(rows)-1,*[rng.randrange(len(rows)) for _ in range(50)]):
                            self.assertEqual(view.record_at(i),rows[i])
                            self.assertLessEqual(view.locate(i)[3],stride)
                    r.extract(embedded,extracted,len(rows))
                    self.assertEqual(extracted.read_bytes(),before)
                    self.assertEqual(archive.read_bytes(),before)
                    with self.assertRaises(ValueError):r.embed(archive,embedded,stride,len(rows))
                    embedded.unlink();extracted.unlink()
    def test_tampering(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/"src.json";rows,_=fixture(src,600)
            archive=root/"base.ghx";embedded=root/"embedded.ghx";bad=root/"bad.ghx"
            paged.pack(src,archive,"fast",113,16,False,len(rows),False,True)
            r.embed(archive,embedded,256,len(rows));wire=embedded.read_bytes()
            a,n=r.extent(embedded)
            forged=bytearray(wire)
            forged[a+c.HEADER.size]=255
            forged[a+n-32:a+n]=hashlib.sha256(forged[a+c.HEADER.size:a+n-32]).digest()
            changed=bytearray(wire);changed[8]^=1
            invalid=(wire[:-1],wire+b"\0",bytes(forged),bytes(changed),
                     wire[:-r.TRAILER.size]+r.TRAILER.pack(r.MAGIC,1,a+1,n-1))
            for data in invalid:
                bad.write_bytes(data)
                with self.assertRaises(ValueError):r.View(bad,len(rows))
            with self.assertRaises(ValueError):r.View(embedded,len(rows)-1)
    def test_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/"src.json";archive=root/"base.ghx";embedded=root/"embedded.ghx"
            fixture(src,0);paged.pack(src,archive,"fast",128,16,False,0,False,True)
            report=r.embed(archive,embedded,256,0)
            self.assertEqual(report["embedded_bytes"],archive.stat().st_size+136+24)
            with r.View(embedded,0) as view:
                self.assertEqual(view.total,0)
                with self.assertRaises(IndexError):view.record_at(0)
if __name__=="__main__":unittest.main()
