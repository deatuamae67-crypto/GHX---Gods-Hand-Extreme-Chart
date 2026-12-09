import json
from pathlib import Path
import tempfile
import unittest
import zlib
import ghx
import ghx_paged as paged
import validate_paged
import validate_ghx


def fixture(path,n=1200):
    notes=[[i//3,i%4,i%11,"type-"+str(i%2)] for i in range(n)]
    if n>9:notes[9]=notes[8]
    path.write_text(json.dumps({"song":{"notes":[{"sectionNotes":notes[:n//2]},
        {"sectionNotes":[]},{"sectionNotes":notes[n//2:]}]}}),encoding="utf-8")


class CompactBlockTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.src=self.root/"chart.json";fixture(self.src)
    def test_roundtrip(self):
        for indexed in (False,True):
            paths=[self.root/f"{indexed}-{i}.ghx" for i in range(5)]
            a,b,c,d,e=paths
            paged.pack(self.src,a,"fast",1024,3,indexed,1200)
            paged.pack(self.src,b,"fast",1024,3,indexed,1200,False,True)
            paged.reframe(a,c);paged.reframe(c,d,False);paged.restore(c,e)
            reports=[validate_paged.validate(p) for p in paths[:4]]
            self.assertTrue(all(x==reports[0] for x in reports))
            self.assertEqual(validate_ghx.validate(e)["actual_notes"],1200)
            self.assertEqual(ghx.verify(e,self.src),1200)
            with paged.PagedReader(a) as old,paged.PagedReader(b) as new,paged.PagedReader(c) as converted,paged.PagedReader(d) as legacy:
                self.assertEqual((old.revision,new.revision,converted.revision,legacy.revision),(3,4,4,3))
                self.assertEqual(list(new.records()),list(old.records()))
                self.assertEqual(list(converted.records()),list(old.records()))
                self.assertEqual(old.chart,new.chart)
                for i in range(old.block_count):
                    self.assertEqual(old.block_payload(i),new.block_payload(i))
                    self.assertEqual(old.block_payload(i),converted.block_payload(i))
                    self.assertEqual(old.block_payload(i),legacy.block_payload(i))
                gain=old.end-new.end
                self.assertGreaterEqual(gain,12*old.block_count)
                self.assertLessEqual(gain,17*old.block_count)
            with self.assertRaises(ValueError):paged.reframe(a,b)
    def test_corruption(self):
        a=self.root/"bad.ghx"
        paged.pack(self.src,a,"fast",256,3,True,1200,False,True)
        original=a.read_bytes()
        with paged.PagedReader(a) as r:
            end=r.end;directory=r.directory;page=r.entry(0)[0]
        for offset,value in ((8,255),(9,0),(9,128),(10,0),(12,original[12]^1),
                             (end-1,original[end-1]^1),(directory,original[directory]^1),
                             (page,original[page]^1),(len(original)-1,original[-1]^1)):
            data=bytearray(original);data[offset]=value;a.write_bytes(data)
            with self.assertRaises((ValueError,zlib.error,EOFError)):validate_paged.validate(a)
            with self.assertRaises((ValueError,zlib.error,EOFError)):
                with paged.PagedReader(a) as r:list(r.records())
        a.write_bytes(original)
        with self.assertRaises(ValueError):validate_paged.validate(a,1199)
    def test_optimize(self):
        candidates=[]
        for width in (0,3,16):
            path=self.root/f"opt-{width}.ghx"
            if width:
                paged.pack(self.src,path,"fast",1024,width,True,1200)
                compact=self.root/f"compact-{width}.ghx";paged.reframe(path,compact)
                candidates.append((compact.stat().st_size,width,True,compact))
            else:ghx.pack(self.src,path,"fast",1024,True,True,1200)
            candidates.append((path.stat().st_size,width,False,path))
        size,width,compact,winner=min(candidates)
        dest=self.root/"winner.ghx"
        report=paged.optimize(self.src,dest,"fast",[1024],[0,3,16],True,1200,compare_headers=True)
        self.assertEqual(report["candidates"],5)
        self.assertEqual((report["bytes"],report["page_rows"],report["revision"]),(size,width,4 if compact else 3 if width else 2))
        self.assertEqual(dest.read_bytes(),winner.read_bytes())
    def test_empty(self):
        src=self.root/"empty.json";src.write_text('{"song":{"notes":[]}}')
        a=self.root/"empty.ghx";paged.pack(src,a,"fast",compact_blocks=True)
        self.assertEqual(validate_paged.validate(a)["actual_notes"],0)
        with paged.PagedReader(a) as r:self.assertEqual(list(r.records()),[])
if __name__=="__main__":unittest.main()
