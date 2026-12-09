import base64
import hashlib
from pathlib import Path
import random
import tempfile
import unittest
import zlib
import ghx
import ghx_paged as paged
import ghx_trained as trained
import overhead_research as research
import train_models
import validate_paged
from test_trained import raw_archive

class OverheadTests(unittest.TestCase):
    def test_banks(self):
        rng=random.Random(741)
        models=[trained.normalize([rng.randrange(100) for _ in range(256)]),
                trained.normalize([10**20]+[0]*255),[16]*256,
                trained.normalize([int(i%17==0) for i in range(256)]),
                trained.normalize(list(range(256)))]
        for mode in research.BANK_MODES:
            packed=research.encode_bank(models,mode)
            self.assertEqual(research.decode_bank(packed),models)
            if mode!="json":
                raw=base64.b64decode(packed["data"])
                for bad in (raw[:-1],raw+b"\0"):
                    with self.assertRaises(ValueError):
                        research.decode_bank(dict(packed,data=base64.b64encode(bad).decode()))
        for mode in ("u16","packed12"):
            size=len(base64.b64decode(research.encode_bank(models,mode)["data"]))
            self.assertEqual(size,5*256*(2 if mode=="u16" else 12)//(1 if mode=="u16" else 8))
    def test_groups(self):
        rows=[];pos=10000;first=8
        for i in range(256):
            stored=i+1;raw=stored*2
            rows.append((pos,first,stored,raw,hashlib.sha256(str(i).encode()).digest()))
            pos+=stored;first+=i+2
        for count in (1,16,64,255,256):
            raw=research.encode_group(rows[:count]);self.assertEqual(research.decode_group(raw,count),rows[:count])
            packed=zlib.compress(raw,9);stored=packed if len(packed)<len(raw) else raw
            digest=ghx.digest(stored)
            self.assertEqual(research.read_group(stored,len(stored),len(raw),digest,count),rows[:count])
            with self.assertRaises(ValueError):research.read_group(stored,len(stored),len(raw),bytes(32),count)
            for bad in (raw[:-1],raw+b"\0"):
                with self.assertRaises(ValueError):research.decode_group(bad,count)
    def test_full_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/"chart.json"
            notes=[[i*4,i%4,i%32,"x"] for i in range(900)]
            src.write_text(ghx.encode_json({"song":{"notes":[{"sectionNotes":notes}]}}))
            for sections in (None,1):
                base=root/f"base-{sections}.ghx";target=root/f"trained-{sections}.ghx"
                paged.pack(src,base,"fast",128,1,True,900,False,True,sections)
                train_models.train(base,target,900,force=True)
                for path in (base,target):
                    old=path.read_bytes();r=research.evaluate(path,900)
                    self.assertEqual(r["actual_notes"],900)
                    self.assertEqual(r["record_sha256"],validate_paged.validate(path)["record_sha256"])
                    self.assertEqual(r["smallest_cost"]["candidate_bytes"],min([len(old)]+[x["candidate_bytes"] for x in r["candidates"]]))
                    self.assertEqual(r["candidates"][0]["candidate_bytes"],len(old))
                    self.assertTrue(r["all_full_hashes_preserved"])
                    self.assertFalse(r["published_archive"]);self.assertEqual(path.read_bytes(),old)
                    with self.assertRaises(ValueError):research.evaluate(path,899)
            empty=root/"empty.ghx";src.write_text('{"song":{"notes":[]}}')
            paged.pack(src,empty,"fast",compact_blocks=True)
            self.assertEqual(research.evaluate(empty)["smallest_cost"]["candidate_bytes"],empty.stat().st_size)

if __name__=="__main__":unittest.main()
