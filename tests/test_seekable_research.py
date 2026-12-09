import tempfile
from pathlib import Path
import random
import unittest
import ghx
import ghx_paged as paged
import ghx_grouped as grouped
import train_models
import seekable_research as s

class SeekableTests(unittest.TestCase):
    def test_seek_and_corruption(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/"bytes";target=root/"archive";out=root/"out"
            raw=random.Random(12).randbytes(180000);source.write_bytes(raw)
            report=s.pack(source,target,65536)
            with s.ByteReader(target,len(raw)) as r:
                for pos,n in ((0,1),(65520,200),(130000,9000),(179990,20)):
                    r.seek(pos);self.assertEqual(r.read(n),raw[pos:pos+n])
                self.assertEqual(r.verify(),report["source_sha256"])
                directory=r.directory
            s.restore(target,out,len(raw));self.assertEqual(out.read_bytes(),raw)
            with self.assertRaises(ValueError):s.ByteReader(target,len(raw)-1)
            for offset in (s.HEADER.size,directory,target.stat().st_size-1):
                bad=root/"bad";data=bytearray(target.read_bytes());data[offset]^=1;bad.write_bytes(data)
                refused=root/"refused"
                with self.assertRaises(ValueError):s.restore(bad,refused,len(raw))
                self.assertFalse(refused.exists())
    def test_all_revisions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/"chart.json"
            src.write_text('{"song":{"notes":[{"sectionNotes":[[1,0,0],[1,0,0],[-0.000,2,1E-20]]},{"sectionNotes":[]}]}}')
            paths={}
            for rev in (1,2):
                path=root/f"{rev}.ghx";ghx.pack(src,path,"fast",indexed=rev==2);paths[rev]=path
            for rev in (3,4,6):
                path=root/f"{rev}.ghx";paged.pack(src,path,"fast",64,1,True,3,False,rev>=4,1 if rev==6 else None);paths[rev]=path
                if rev in (4,6):
                    trained=root/f"{rev+1}.ghx";train_models.train(path,trained,3,True);paths[rev+1]=trained
            paths[8]=root/"8.ghx";grouped.reframe(paths[7],paths[8],(16,),3,True)
            with ghx.Reader(paths[1]) as r:expected=list(r.records())
            for rev,path in paths.items():
                target=root/f"{rev}.gxs";s.pack(path,target,65536)
                with s.ByteReader(target,path.stat().st_size) as stream,s.reader(stream) as r:
                    self.assertEqual(r.revision,rev);self.assertEqual(list(r.records(3)),expected)
                    self.assertEqual(stream.verify(),s.r.file_digest(path))
if __name__=="__main__":unittest.main()
