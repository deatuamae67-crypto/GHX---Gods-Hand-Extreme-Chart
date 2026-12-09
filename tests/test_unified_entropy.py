import tempfile
from pathlib import Path
import unittest
import ghx
import ghx_paged as paged
import ghx_grouped as grouped
import unified_entropy_research as r
import precision_benchmark

class UnifiedEntropyTests(unittest.TestCase):
    def test_variants(self):
        raw=bytearray()
        for i in range(256):
            note=b'[0,1,0,"same"]' if i%31 else b'[-0.000,2,1E-20,{"a":"b,c"}]'
            raw.extend(ghx.RECORD.pack(i//128,len(note)));raw.extend(note)
        raw=bytes(raw);options=r.candidates(raw)
        self.assertEqual({x[0][0] for x in options},{0,1,2})
        for payload,_,_ in options:
            self.assertEqual(r.decode(payload,len(raw)),raw)
            self.assertEqual(r.decode(payload,len(raw),True),raw)
            for bad in (payload[:-1],payload+b"\0",bytes([3])+payload[1:]):
                for independent in (False,True):
                    with self.assertRaises(ValueError):r.decode(bad,len(raw),independent)
            # Hypothetical IDs must remain unsupported by official readers.
            with self.assertRaises(ValueError):ghx.decompress(r.TAG,payload,len(raw))
        chosen=r.choose(options,"unified")
        self.assertEqual(len(chosen[0]),min(len(x[0]) for x in options))
        for policy in ("precision","context","shared"):
            self.assertLessEqual(len(chosen[0]),len(r.choose(options,policy)[0]))
    def test_full_cost(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/"source.json";base=root/"base.ghx";dest=root/"grouped.ghx"
            expected=precision_benchmark.skewed(src,1000)
            paged.pack(src,base,"fast",1024,16,False,1000,False,True)
            grouped.reframe(base,dest,(16,),1000,True);original=dest.read_bytes()
            report=r.evaluate(dest,1000,False)
            self.assertEqual(report["record_sha256"],expected)
            self.assertEqual(report["actual_notes"],1000)
            self.assertEqual(report["best_bytes"],min(len(original),*report["hypothetical_bytes"].values()))
            self.assertFalse(report["published_archive"])
            self.assertEqual(dest.read_bytes(),original)
if __name__=="__main__":unittest.main()
