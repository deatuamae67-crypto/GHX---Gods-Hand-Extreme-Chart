import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import ghx
import ghx_stage
import ghx_stage_index
import ghx_prefix_resume as resume
import validate_paged

class PrefixResumeTests(unittest.TestCase):
    def fixture(self,root):
        src=root/"chart.json";stage=root/"stage";index=root/"index"
        note='[-0.000,1,1E-20,"'+("x"*300)+'"]'
        empty='{"sectionNotes":[],"padding":"'+("y"*70000)+'"}'
        src.write_text('{"song":{"notes":['+empty+',{"sectionNotes":['+
                       ','.join([note]*800)+']},'+empty+',{"sectionNotes":['+
                       ','.join(['[12,3,0]']*300)+']}],"name":"prefix"}}',encoding="utf-8")
        built=ghx_stage.build(src,stage,1100)
        indexed=ghx_stage_index.build(src,stage,index,65536,1100)
        return src,stage,index,built,indexed
    def test_resume_and_tail_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src,stage,index,built,indexed=self.fixture(root)
            for section,group,adaptive in ((None,0,False),(1,64,True)):
                dest=root/"out";work=root/"work";plain=root/"plain";other=root/"other"
                args=(src,stage,index,dest,work,"fast",8192,4,True,True,section,group,1100)
                first=resume.pack(*args,adaptive=adaptive,stop_after_chunks=3)
                self.assertTrue(first["paused"]);self.assertFalse(dest.exists())
                state=json.loads((work/"state.json").read_text())
                self.assertEqual(state["chunk"],3)
                prefix=(work/"prefix.bin").read_bytes()
                log=(work/"rows.bin").read_bytes()
                for path in (work/"prefix.bin",work/"rows.bin"):
                    with path.open("ab") as f:f.write(b"uncommitted tail")
                second=resume.pack(*args,adaptive=adaptive,stop_after_chunks=1)
                self.assertEqual(second["recovered_chunks"],3)
                self.assertTrue((work/"prefix.bin").read_bytes().startswith(prefix))
                self.assertTrue((work/"rows.bin").read_bytes().startswith(log))
                final=resume.pack(*args,adaptive=adaptive)
                self.assertEqual(final["recovered_chunks"],4);self.assertEqual(final["record_sha256"],built["record_sha256"])
                expected=dest.read_bytes()
                resume.pack(src,stage,index,plain,other,*args[5:],adaptive=adaptive)
                self.assertEqual(plain.read_bytes(),expected)
                dest.unlink()
                with patch.object(ghx,"compress",side_effect=AssertionError("unexpected recompression")), \
                     patch.object(ghx_stage_index.Index,"records",side_effect=AssertionError("already committed chunk replay")):
                    result=resume.pack(*args,adaptive=adaptive)
                self.assertEqual(result["new_chunks"],0);self.assertEqual(dest.read_bytes(),expected)
                self.assertEqual(validate_paged.validate(dest,1100)["record_sha256"],built["record_sha256"])
                dest.unlink();plain.unlink()
                import shutil
                shutil.rmtree(work);shutil.rmtree(other)
    def test_corruption_and_setting_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src,stage,index,_,_=self.fixture(root);dest=root/"out";work=root/"work"
            args=(src,stage,index,dest,work,"fast",8192,4,True,True,None,0,1100)
            resume.pack(*args,stop_after_chunks=3)
            for path in (work/"prefix.bin",work/"rows.bin"):
                data=path.read_bytes();self.assertTrue(data)
                path.write_bytes(data[:-1]+bytes([data[-1]^1]))
                with self.assertRaises(ValueError):resume.pack(*args)
                self.assertFalse(dest.exists());path.write_bytes(data)
            with self.assertRaises(ValueError):resume.pack(*args,adaptive=True)
            lock=work/"lock";lock.mkdir()
            with self.assertRaises(FileExistsError):resume.pack(*args)
            lock.rmdir()
    def test_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/"src";stage=root/"stage";index=root/"index";dest=root/"out"
            src.write_text('{"song":{"notes":[]}}')
            ghx_stage.build(src,stage,0);ghx_stage_index.build(src,stage,index,max_notes=0)
            report=resume.pack(src,stage,index,dest,root/"work","fast",max_notes=0)
            self.assertEqual(report["actual_notes"],0)
if __name__=="__main__":unittest.main()
