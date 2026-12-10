import hashlib
from pathlib import Path
import random
import tempfile
import unittest
from unittest.mock import patch
import ghx
import ghx_paged as paged
import ghx_resume as resume
import validate_paged

class AdaptiveResumeTests(unittest.TestCase):
    def source(self,root):
        src=root/"chart.json";rng=random.Random(855)
        with src.open("wb") as out:
            out.write(b'{"song":{"notes":[{"sectionNotes":[')
            for i in range(1200):
                note=b'[0,1,0,"Normal"]' if i//150%2==0 else ghx.encode_json([i*7,rng.randrange(4),rng.randrange(500),rng.randbytes(32).hex()]).encode()
                if i:out.write(b",")
                out.write(note)
            out.write(b']}]}}')
        return src
    def test_adaptive_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=self.source(root)
            for compact,section,group,indexed in ((False,None,0,True),(True,None,0,False),(True,1,0,True),(True,1,64,True)):
                dest=root/"out";journal=root/"state";plain=root/"plain"
                args=(src,dest,journal,"fast",4096,4,indexed,compact,section,group,1200)
                a=resume.pack(*args,adaptive=True,stop_after=3)
                self.assertTrue(a["paused"]);self.assertFalse(dest.exists())
                saved=journal.read_bytes();self.assertEqual(saved[:8],resume.MAGIC_ADAPTIVE)
                b=resume.pack(*args,adaptive=True,stop_after=2)
                self.assertEqual((b["reused_blocks"],b["new_blocks"]),(3,2))
                c=resume.pack(*args,adaptive=True);self.assertEqual(c["reused_blocks"],5)
                reference=dest.read_bytes()
                if not group:
                    paged.pack(src,plain,"fast",4096,4,indexed,1200,True,compact,section)
                    self.assertEqual(reference,plain.read_bytes());plain.unlink()
                self.assertEqual(validate_paged.validate(dest,1200)["record_sha256"],c["record_sha256"])
                dest.unlink()
                with patch.object(ghx,"compress",side_effect=AssertionError("recompression")):
                    final=resume.pack(*args,adaptive=True)
                self.assertEqual(final["new_blocks"],0);self.assertEqual(dest.read_bytes(),reference);dest.unlink()
                journal.write_bytes(saved[:-1]);result=resume.pack(*args,adaptive=True)
                self.assertTrue(result["repaired_tail"]);self.assertEqual(result["reused_blocks"],2)
                self.assertEqual(dest.read_bytes(),reference);dest.unlink()
                journal.write_bytes(saved[:-1]+bytes([saved[-1]^1]))
                with self.assertRaises(ValueError):resume.pack(*args,adaptive=True)
                self.assertFalse(dest.exists())
                journal.write_bytes(saved)
                with self.assertRaises(ValueError):resume.pack(*args)
                journal.unlink()
    def test_multi_frame_window(self):
        note=b'[0,1,0]';record=ghx.RECORD.pack(0,len(note))+note
        raw=record*10
        parts=[(record*4,4,0,record*4),(record*6,6,0,record*6)]
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"journal";config={"schema":2,"adaptive":True}
            with resume.AdaptiveJournal(path,config) as j:j.append(raw,10,parts)
            original=path.read_bytes()
            with resume.AdaptiveJournal(path,config) as j:
                self.assertEqual(j.recover(raw,10),tuple(parts));j.finish()
            # A split in the middle of a note must never be accepted.
            bad=[(raw[:11],1,0,raw[:11]),(raw[11:],9,0,raw[11:])]
            with self.assertRaises(ValueError):resume.check_partition(raw,10,bad)
            # Every possible truncation within the final selected frame rolls back the window.
            for cut in (1,len(parts[-1][3]),len(parts[-1][3])+10):
                path.write_bytes(original[:-cut])
                with resume.AdaptiveJournal(path,config) as j:
                    self.assertIsNone(j.recover(raw,10));self.assertTrue(j.repaired)
                    j.append(raw,10,parts)
                self.assertEqual(path.read_bytes(),original)
if __name__=="__main__":unittest.main()
