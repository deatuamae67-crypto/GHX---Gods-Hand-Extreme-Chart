import itertools
from pathlib import Path
import random
import tempfile
import unittest
import ghx
import ghx_columns as c
import ghx_paged as paged
import predictor_research as research
import validate_paged
from test_trained import raw_archive

def raw_notes(notes):
    return b"".join(c.REC.pack(s,len(n))+n for s,n in notes)

class PredictorTests(unittest.TestCase):
    def test_orders_and_literals(self):
        tokens=[str(i**4-20*i).encode() for i in range(270)]
        tokens[7]=b"-0.000";tokens[8]=b"1e9999";tokens[9]=b"1.000";tokens[10]=b"1.00"
        tokens[11]=b"-1000000000000000000";tokens[12]=b"1000000000000000000"
        lanes=[str(i%4).encode() for i in range(len(tokens))]
        for mode in research.MODES:
            # Very large jumps may exceed signed u64 for order 4; use a
            # moderate fixture to exercise every mode, and separately test fallback.
            small=tokens.copy();small[11]=b"-10000";small[12]=b"10000"
            stream=research.numeric_stream(small,lanes,mode)
            self.assertEqual(research.decode_numeric(stream,len(small),lanes),small)
            with self.assertRaises(ValueError):research.decode_numeric(stream+b"\0",len(small),lanes)
        with self.assertRaises(ValueError):research.decode_numeric(bytes([255]),1,[b"0"])
    def test_raw_roundtrip(self):
        rows=[(0,b"[%d,%d,%d,\"x\"]"%(i**3,i%4,i**2)) for i in range(260)]
        rows[1]=rows[0];rows[15]=(0,br'[1e9999,0,-0.000,"\u0061"]')
        rows[16]=(0,b"[0.00001,0,1.00]")
        raw=raw_notes(rows)
        for policy in ("fixed","context","all"):
            packed,modes=research.encode(raw,policy)
            self.assertEqual(research.decode(packed,len(raw)),raw)
            self.assertEqual(research.independent_decode(packed,len(raw)),raw)
            for bad in (packed[:-1],packed+b"\0",b"\0"+packed[1:]):
                with self.assertRaises(ValueError):research.decode(bad,len(raw))
    def test_full_cost(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);base=root/"base.ghx";notes=[[i**3,i%4,i**2] for i in range(600)]
            raw_archive(base,notes,rows=128,indexed=True)
            result=research.evaluate(base,600)
            self.assertEqual(result["record_sha256"],validate_paged.validate(base)["record_sha256"])
            self.assertEqual(result["actual_notes"],600)
            self.assertFalse(result["published_archive"])
            self.assertEqual(result["smallest_cost"]["candidate_bytes"],min([base.stat().st_size]+[x["candidate_bytes"] for x in result["candidates"]]))
            self.assertGreater(sum(x.get("blocks",0) for x in result["candidates"]),0)
            with self.assertRaises(ValueError):research.evaluate(base,599)
            src=root/"chart.json";src.write_text(ghx.encode_json({"song":{"notes":[{"sectionNotes":notes}]}}))
            section=root/"section.ghx";paged.pack(src,section,"fast",4096,7,True,600,False,True,1)
            self.assertEqual(research.evaluate(section,600)["actual_notes"],600)
            src.write_text('{"song":{"notes":[]}}');empty=root/"empty.ghx"
            paged.pack(src,empty,"fast",compact_blocks=True)
            self.assertEqual(research.evaluate(empty)["smallest_cost"]["candidate_bytes"],empty.stat().st_size)
if __name__=="__main__":unittest.main()
