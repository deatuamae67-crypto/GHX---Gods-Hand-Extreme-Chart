import hashlib
from pathlib import Path
import tempfile
import unittest
import ghx
import ghx_stage as stage
import ghx_stage_index as index
import train_models

class StageIndexTests(unittest.TestCase):
    def fixture(self,root):
        source=root/"chart.json";cache=root/"stage";side=root/"index"
        note='[-0.000,1,1E-20,"'+("x"*300)+'"]'
        # Empty section-only regions and a note section spanning several chunks.
        empty='{"sectionNotes":[],"padding":"'+("y"*70000)+'"}'
        source.write_text('{"song":{"notes":['+empty+','+empty+',{"sectionNotes":['+
                          ','.join([note]*800)+']},'+empty+',{"sectionNotes":['+
                          ','.join(['[12,3,0]']*300)+']}],"name":"indexed"}}',encoding="utf-8")
        built=stage.build(source,cache,1100)
        return source,cache,side,built
    def test_ranges(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source,cache,side,built=self.fixture(root)
            result=index.build(source,cache,side,65536,1100);self.assertGreater(result["chunks"],4)
            expected=[]
            with stage.Stage(cache,train_models.fingerprint(source),1100) as s:s.replay(lambda section,data:expected.append((section,data)),lambda *_:None)
            with index.Index(cache,side) as ix:
                self.assertEqual(ix.verify(source,1100)["actual_notes"],1100)
                for a,b in ((0,1),(190,210),(799,801),(1099,1100),(0,1100),(1100,1100)):
                    actual=[];report=ix.records(a,b,lambda section,data:actual.append((section,data)))
                    self.assertEqual(actual,expected[a:b]);self.assertEqual(report["actual_notes"],b-a)
                    if a==0 and b==1:self.assertLess(report["chunks_read"],ix.count)
                with self.assertRaises(ValueError):ix.records(0,1101,lambda *_:None)
                with self.assertRaises(ValueError):ix.records(0,10,lambda *_:None,max_notes=9)
                self.assertEqual(hashlib.sha256(b"".join(ghx.RECORD.pack(s,len(d))+d for s,d in expected)).hexdigest(),built["record_sha256"])
    def test_corruption(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source,cache,side,_=self.fixture(root);index.build(source,cache,side,65536,1100)
            raw=side.read_bytes();bad=bytearray(raw);bad[index.HEADER.size+20]^=1;side.write_bytes(bad)
            with self.assertRaises(ValueError):index.Index(cache,side)
            side.write_bytes(raw)
            with index.Index(cache,side) as ix:
                row=ix.entry(ix.locate(0))
            data=bytearray(cache.read_bytes());data[row[0]+stage.EVENT.size]^=1;cache.write_bytes(data)
            with index.Index(cache,side) as ix:
                with self.assertRaises(ValueError):ix.records(0,1,lambda *_:self.fail("corrupt chunk emitted a note"))
                with self.assertRaises(ValueError):ix.verify(source,1100)
    def test_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/"src";cache=root/"stage";side=root/"index"
            source.write_text('{"song":{"notes":[]}}');stage.build(source,cache,0)
            self.assertEqual(index.build(source,cache,side,max_notes=0)["chunks"],0)
            with index.Index(cache,side) as ix:
                self.assertEqual(ix.records(0,0,lambda *_:None,max_notes=0)["actual_notes"],0)
if __name__=="__main__":unittest.main()
