import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import ghx
import ghx_paged as paged
import ghx_resume as resume
import validate_paged

class ResumeTests(unittest.TestCase):
    def fixture(self,root):
        src=root/"chart.json";src.write_text('{"song":{"notes":[{"sectionNotes":['+
            ','.join('[%d,%d,0,"Normal"]'%(i*7,i%4) for i in range(130))+
            ']},{"sectionNotes":[]},{"sectionNotes":['+','.join(['[-0.000,1,1E-20]']*130)+']}]}}')
        return src
    def test_resume_all_layouts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=self.fixture(root)
            for compact,section,group in ((False,None,0),(True,None,0),(True,1,0),(True,None,16),(True,1,64)):
                dest=root/"out.ghx";journal=root/"state";plain=root/"plain.ghx"
                args=(src,dest,journal,"fast",240,4,True,compact,section,group,260)
                first=resume.pack(*args,stop_after=3)
                self.assertTrue(first["paused"]);self.assertFalse(dest.exists())
                second=resume.pack(*args,stop_after=2)
                self.assertEqual(second["reused_blocks"],3);self.assertEqual(second["new_blocks"],2)
                third=resume.pack(*args)
                self.assertEqual(third["reused_blocks"],5);self.assertTrue(third["valid"])
                if not group:
                    paged.pack(src,plain,"fast",240,4,True,260,False,compact,section)
                    self.assertEqual(dest.read_bytes(),plain.read_bytes());plain.unlink()
                with paged.PagedReader(dest) as reader:
                    self.assertEqual(len(list(reader.records(260))),260)
                self.assertEqual(validate_paged.validate(dest,260)["record_sha256"],third["record_sha256"])
                with self.assertRaises(ValueError):resume.pack(*args)
                dest.unlink();journal.unlink()
    def test_tail_and_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=self.fixture(root);dest=root/"out";journal=root/"state"
            args=(src,dest,journal,"fast",240,4,True,True,None,0,260)
            resume.pack(*args,stop_after=3);saved=journal.read_bytes()
            # Simulate incomplete header and incomplete payload by removing
            # bytes from the third committed frame; two complete frames survive.
            for removed in (1,):
                journal.write_bytes(saved[:-removed])
                result=resume.pack(*args)
                self.assertEqual(result["reused_blocks"],2);self.assertTrue(result["repaired_tail"]);dest.unlink()
            journal.write_bytes(saved+b"partial")
            result=resume.pack(*args)
            self.assertEqual(result["reused_blocks"],3);self.assertTrue(result["repaired_tail"]);dest.unlink()
            journal.write_bytes(saved[:-1]+bytes([saved[-1]^1]))
            with self.assertRaises(ValueError):resume.pack(*args)
            self.assertFalse(dest.exists())
            journal.write_bytes(saved)
            with self.assertRaises(ValueError):resume.pack(*args[:4],241,*args[5:])
            src.write_bytes(src.read_bytes()+b"\n")
            with self.assertRaises(ValueError):resume.pack(*args)
            self.assertFalse(dest.exists())
    def test_complete_replay_without_encoder(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=self.fixture(root);dest=root/"out";journal=root/"state"
            args=(src,dest,journal,"fast",240,4,True,True,None,0,260)
            first=resume.pack(*args);original=dest.read_bytes();dest.unlink()
            with patch.object(ghx,"compress",side_effect=AssertionError("unexpected recompression")):
                second=resume.pack(*args)
            self.assertEqual(second["new_blocks"],0)
            self.assertEqual(second["reused_blocks"],first["new_blocks"])
            self.assertEqual(dest.read_bytes(),original)
    def test_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=self.fixture(root);dest=root/"out";journal=root/"state"
            lock=root/"state.lock";lock.write_text("external owner")
            with self.assertRaises(FileExistsError):resume.pack(src,dest,journal,"fast")
            self.assertEqual(lock.read_text(),"external owner");self.assertFalse(dest.exists())
if __name__=="__main__":unittest.main()
