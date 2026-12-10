"""Verify bounded one-read chunk snapshots and deferred transactional replay."""
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import ghx
import ghx_stage as st
import ghx_stage_index as si
import ghx_prefix_resume as resume
import train_models

class StageIOTests(unittest.TestCase):
    def fixture(self,root):
        src=root/"src";stage=root/"stage";index=root/"index"
        src.write_text('{"song":{"notes":[{"sectionNotes":['+
                       ','.join('[%d,1,0,"%s"]'%(i,"x"*200) for i in range(1000))+
                       ']},{"sectionNotes":[],"padding":"'+("y"*70000)+'"}]}}',encoding="utf-8")
        built=st.build(src,stage,1000);si.build(src,stage,index,65536,1000)
        return src,stage,index,built
    def test_snapshot_and_streaming_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            src,stage,index,built=self.fixture(Path(tmp))
            with si.Index(stage,index) as ix:
                a=[];b=[];sections=[];other=[]
                for j in range(ix.count):
                    row=ix.entry(j)
                    report=ix.visit_chunk(j,lambda s,d:a.append((s,d)),lambda s,d:sections.append((s,d)))
                    self.assertEqual(report["event_bytes_read"],row[1]-row[0])
                    with patch.object(si,"SNAPSHOT_LIMIT",0):
                        report=ix.visit_chunk(j,lambda s,d:b.append((s,d)),lambda s,d:other.append((s,d)))
                    self.assertEqual(report["event_bytes_read"],2*(row[1]-row[0]))
                self.assertEqual(a,b);self.assertEqual(sections,other)
                chosen=[];report=ix.records(299,701,lambda s,d:chosen.append((s,d)))
                self.assertEqual(chosen,a[299:701])
                with patch.object(si,"SNAPSHOT_LIMIT",0):
                    slow=ix.records(299,701,lambda *_:None)
                self.assertEqual(slow["event_bytes_read"],2*report["event_bytes_read"])
    def test_corruption_before_callbacks(self):
        with tempfile.TemporaryDirectory() as tmp:
            src,stage,index,_=self.fixture(Path(tmp))
            with si.Index(stage,index) as ix:
                a,z,*_=ix.entry(0)
            data=bytearray(stage.read_bytes());data[a+st.EVENT.size]^=1;stage.write_bytes(data)
            with si.Index(stage,index) as ix:
                for limit in (0,si.SNAPSHOT_LIMIT):
                    with patch.object(si,"SNAPSHOT_LIMIT",limit):
                        with self.assertRaises(ValueError):
                            ix.visit_chunk(0,lambda *_:self.fail("corrupt event emitted"),lambda *_:self.fail("corrupt section emitted"))
    def test_deferred_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src,stage,index,built=self.fixture(root)
            binding=train_models.fingerprint(src);stage_hash=train_models.fingerprint(stage)
            h=hashlib.sha256()
            with st.Stage(stage,binding,1000,defer_event_verification=True) as s:
                chart=s.replay(lambda section,data:h.update(ghx.RECORD.pack(section,len(data))+data),
                               lambda *_:None,check_notes=True,expected_stage_sha256=stage_hash)
                self.assertEqual(h.hexdigest(),built["record_sha256"])
                with self.assertRaises(ValueError):s.replay(lambda *_:None,expected_stage_sha256=b"\0"*32)
            dest=root/"out";work=root/"work"
            result=resume.pack(src,stage,index,dest,work,"fast",max_notes=1000,persist_pages=True)
            self.assertEqual(result["record_sha256"],built["record_sha256"])
            data=bytearray(stage.read_bytes());data[st.HEADER.size+st.EVENT.size]^=1;stage.write_bytes(data)
            with st.Stage(stage,binding,1000,defer_event_verification=True) as s:
                with self.assertRaises(ValueError):s.replay(lambda *_:None,expected_stage_sha256=stage_hash)
if __name__=="__main__":unittest.main()
