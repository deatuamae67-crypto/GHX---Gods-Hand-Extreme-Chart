import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import ghx
import ghx_resume as resume
import ghx_stage as stage
import train_models
import validate_paged

class StageTests(unittest.TestCase):
    def source(self,root):
        path=root/"chart.json"
        path.write_text('{"extra":"before","song":{"notes":[{"sectionNotes":['+
                        ','.join(['[-0.000,1,1E-20,{"x":"a,b"}]']*300)+
                        '],"lengthInSteps":16},{"sectionNotes":[]},{"extra":true},{"sectionNotes":['+
                        ','.join(['[12,3,0,"same"]']*300)+']}],"name":"after"}}',encoding="utf-8")
        return path
    def test_stage_and_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=self.source(root);cache=root/"stage";built=stage.build(src,cache,600)
            self.assertEqual((built["actual_notes"],built["sections"]),(600,4))
            for indexed,adaptive,sections,group in ((False,False,None,0),(True,True,None,0),(True,True,1,64)):
                dest=root/"out";journal=root/"journal";plain=root/"plain";other=root/"other"
                args=(src,dest,journal,"fast",2048,4,indexed,True,sections,group,600)
                # Resume from a journal produced without the stage.
                first=resume.pack(*args,adaptive=adaptive,stop_after=2)
                self.assertTrue(first["paused"])
                with patch.object(ghx,"parse_chart",side_effect=AssertionError("JSON parser reentered")):
                    final=resume.pack(*args,adaptive=adaptive,stage=cache)
                    self.assertTrue(final["staged"]);self.assertEqual(final["reused_blocks"],2)
                reference=resume.pack(src,plain,other,*args[3:],adaptive=adaptive)
                self.assertEqual(dest.read_bytes(),plain.read_bytes())
                self.assertEqual(validate_paged.validate(dest,600)["record_sha256"],built["record_sha256"])
                self.assertEqual(reference["record_sha256"],final["record_sha256"])
                for p in (dest,journal,plain,other):p.unlink()
    def test_reject_corrupt_or_changed_stage(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=self.source(root);cache=root/"stage";stage.build(src,cache,600)
            original=cache.read_bytes();dest=root/"out";journal=root/"journal"
            for index in (stage.HEADER.size+stage.EVENT.size, len(original)-stage.FOOTER.size-1):
                damaged=bytearray(original);damaged[index]^=1;cache.write_bytes(damaged)
                with self.assertRaises(ValueError):resume.pack(src,dest,journal,"fast",stage=cache,max_notes=600)
                self.assertFalse(dest.exists());self.assertFalse(journal.exists())
            cache.write_bytes(original[:-1])
            with self.assertRaises(ValueError):resume.pack(src,dest,journal,"fast",stage=cache,max_notes=600)
            cache.write_bytes(original);src.write_bytes(src.read_bytes()+b"\n")
            with self.assertRaises(ValueError):resume.pack(src,dest,journal,"fast",stage=cache,max_notes=600)
            self.assertFalse(dest.exists());self.assertFalse(journal.exists())
    def test_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/"empty";cache=root/"stage";dest=root/"out"
            src.write_text('{"song":{"notes":[]}}')
            report=stage.build(src,cache,0)
            self.assertEqual(report["record_sha256"],hashlib.sha256(b"").hexdigest())
            result=resume.pack(src,dest,root/"journal","fast",max_notes=0,stage=cache)
            self.assertEqual(result["actual_notes"],0)
if __name__=="__main__":unittest.main()
