import hashlib
from pathlib import Path
import random
import tempfile
import unittest
import ghx
import ghx_paged as paged
import ghx_grouped as grouped
import ordinal_index_research as r

def fixture(path,n):
    rows=[(0,b"[%d,%d,0]"%(i*3,i%4)) for i in range(n)]
    path.write_bytes(b'{"song":{"notes":[{"sectionNotes":['+b",".join(note for _,note in rows)+b']}]}}')
    digest=hashlib.sha256(b"".join(ghx.RECORD.pack(s,len(note))+note for s,note in rows)).hexdigest()
    return rows,digest

class OrdinalIndex(unittest.TestCase):
    def test_existing_revisions_and_queries(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/"src.json";rows,digest=fixture(src,1700)
            paths=[root/"legacy.ghx",root/"compact.ghx",root/"grouped.ghx"]
            paged.pack(src,paths[0],"fast",113,16,False,len(rows),False,False)
            paged.pack(src,paths[1],"fast",193,16,False,len(rows),False,True)
            grouped.reframe(paths[1],paths[2],(16,),len(rows),True)
            rng=random.Random(921)
            for path in paths:
                original=path.read_bytes()
                for stride in r.STRIDES:
                    idx=root/"ordinal.ghoi";report=r.build(path,idx,stride,len(rows))
                    self.assertEqual(report["record_sha256"],digest)
                    self.assertEqual(report["index_bytes"],idx.stat().st_size)
                    self.assertEqual(report["index_entries"],(len(rows)+stride-1)//stride)
                    with r.View(path,idx,len(rows)) as view:
                        ordinals={0,len(rows)-1,min(stride,len(rows)-1),min(stride-1,len(rows)-1)}
                        ordinals.update(rng.randrange(len(rows)) for _ in range(50))
                        for i in ordinals:
                            block,first,count,steps=view.locate(i)
                            self.assertLessEqual(steps,stride)
                            self.assertLessEqual(first,i)
                            self.assertLess(i,first+count)
                            self.assertEqual(view.record_at(i),rows[i])
                        for i in (-1,len(rows),True,1.5):
                            with self.assertRaises(IndexError):view.record_at(i)
                    self.assertEqual(path.read_bytes(),original)
    def test_worst_case_and_corruption(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/"src.json";archive=root/"archive.ghx";idx=root/"ordinal.ghoi"
            rows,_=fixture(src,300)
            paged.pack(src,archive,"fast",1,16,False,len(rows),False,True)
            r.build(archive,idx,256,len(rows));original=idx.read_bytes()
            with r.View(archive,idx,len(rows)) as view:
                self.assertEqual(view.locate(255),(255,255,1,256))
                self.assertEqual(view.record_at(255),rows[255])
                self.assertEqual(view.locate(256),(256,256,1,1))
            table=bytearray(original[r.HEADER.size:-r.DIGEST]);table[0]^=1
            forged=original[:r.HEADER.size]+table+hashlib.sha256(table).digest()
            for bad in (original[:-1],original+b"\0",b"XXXX"+original[4:],forged):
                idx.write_bytes(bad)
                with self.assertRaises(ValueError):r.View(archive,idx,len(rows))
            idx.write_bytes(original)
            with self.assertRaises(ValueError):r.View(archive,idx,len(rows)-1)
            other=root/"other.ghx";fixture(src,301)
            paged.pack(src,other,"fast",1,16,False,301,False,True)
            with self.assertRaises(ValueError):r.View(other,idx,301)
            with self.assertRaises(ValueError):r.build(archive,archive,256,len(rows))
    def test_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/"src.json";archive=root/"empty.ghx";idx=root/"empty.ghoi"
            fixture(src,0)
            paged.pack(src,archive,"fast",128,16,False,0,False,True)
            result=r.build(archive,idx,256,0)
            self.assertEqual(result["index_entries"],0)
            self.assertEqual(result["index_bytes"],r.HEADER.size+r.DIGEST)
            with r.View(archive,idx,0) as view:
                with self.assertRaises(IndexError):view.record_at(0)
if __name__=="__main__":unittest.main()
