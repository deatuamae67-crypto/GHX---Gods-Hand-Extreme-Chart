import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import ghx
import ghx_paged
import ghx_sections
import ghx_prefix_resume as resume
import ghx_stage
import ghx_stage_index
import validate_paged

class PersistentPageTests(unittest.TestCase):
    def fixture(self,root):
        src=root/"chart.json";stage=root/"stage";index=root/"index"
        # Empty sections plus sections crossing chunk and page boundaries.
        sections=[]
        for i in range(13):
            notes=['[-0.000,1,1E-20,"'+("x"*300)+'"]']*(0 if i%4==0 else 200)
            sections.append('{"sectionNotes":['+','.join(notes)+'],"padding":"'+("y"*12000)+'"}')
        src.write_text('{"song":{"notes":['+','.join(sections)+'],"name":"pages"}}',encoding="utf-8")
        built=ghx_stage.build(src,stage,2000)
        ghx_stage_index.build(src,stage,index,65536,2000)
        return src,stage,index,built
    def test_equal_v1_and_v2(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src,stage,index,built=self.fixture(root)
            for section,group,indexed,adaptive in ((None,0,False,False),(3,64,True,True)):
                dest=root/"out";work=root/"work";plain=root/"plain";old=root/"old"
                args=(src,stage,index,dest,work,"fast",8192,5,indexed,True,section,group,2000)
                a=resume.pack(*args,adaptive=adaptive,persist_pages=True,stop_after_chunks=3)
                self.assertTrue(a["paused"]);self.assertFalse(dest.exists())
                state=json.loads((work/"state.json").read_text())
                self.assertEqual(state["config"]["prefix_schema"],2)
                self.assertGreater(state["pages"]["files"]["block_pages"][0],0)
                for key in resume.PAGE_FILES:
                    with (work/(key+".bin")).open("ab") as f:f.write(b"uncommitted")
                b=resume.pack(*args,adaptive=adaptive,persist_pages=True)
                self.assertEqual(b["recovered_chunks"],3)
                self.assertEqual(b["record_sha256"],built["record_sha256"])
                resume.pack(src,stage,index,plain,old,*args[5:],adaptive=adaptive)
                self.assertEqual(dest.read_bytes(),plain.read_bytes())
                original=dest.read_bytes();dest.unlink()
                with patch.object(ghx,"compress",side_effect=AssertionError("recompression")), \
                     patch.object(ghx_stage_index.Index,"visit_chunk",side_effect=AssertionError("chunk replay")):
                    final=resume.pack(*args,adaptive=adaptive,persist_pages=True)
                self.assertEqual(final["new_chunks"],0);self.assertEqual(dest.read_bytes(),original)
                self.assertEqual(validate_paged.validate(dest,2000)["record_sha256"],built["record_sha256"])
                dest.unlink();plain.unlink()
                import shutil
                shutil.rmtree(work);shutil.rmtree(old)
    def test_committed_page_corruption(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src,stage,index,_=self.fixture(root);dest=root/"out";work=root/"work"
            args=(src,stage,index,dest,work,"fast",8192,4,True,True,1,64,2000)
            resume.pack(*args,persist_pages=True,stop_after_chunks=4)
            for key in ("block_pages","block_entries","section_pages","section_entries","section_log"):
                path=work/(key+".bin");data=path.read_bytes();self.assertTrue(data,key)
                path.write_bytes(data[:-1]+bytes([data[-1]^1]))
                with self.assertRaises(ValueError):resume.pack(*args,persist_pages=True)
                self.assertFalse(dest.exists());path.write_bytes(data)
            with self.assertRaises(ValueError):resume.pack(*args)
    def test_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/"src";stage=root/"stage";index=root/"index";dest=root/"out"
            src.write_text('{"song":{"notes":[]}}')
            ghx_stage.build(src,stage,0);ghx_stage_index.build(src,stage,index,max_notes=0)
            report=resume.pack(src,stage,index,dest,root/"work","fast",section_rows=2,group_width=16,max_notes=0,persist_pages=True)
            self.assertEqual(report["actual_notes"],0)
if __name__=="__main__":unittest.main()
