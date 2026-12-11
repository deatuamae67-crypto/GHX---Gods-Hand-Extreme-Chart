import hashlib
from pathlib import Path
import random
import tempfile
import unittest
import ghx
import ghx_paged as paged
import record_dictionary_research as base
import binary_symbol_entropy_research as r

def raw(ids):
    notes=(b"[0,1,0]",b"[1,1,0]")
    return b"".join(ghx.RECORD.pack(0,len(notes[i]))+notes[i] for i in ids)

class BinaryEntropyTests(unittest.TestCase):
    def test_models(self):
        rng=random.Random(921)
        cases=(bytes([0,1]),bytes([0,1])*4096,
               bytes([0]*9999+[1]),
               bytes([0]+[rng.getrandbits(1) for _ in range(4096)]))
        for ids in cases:
            for p in r.PRECISIONS:
                for ctx in (0,1):
                    f=r.train(ids,p,ctx);wire=r.encode_ids(ids,p,f,ctx)
                    self.assertEqual(r.decode_ids(wire,len(ids),p,f,ctx),ids)
                    for bad in (wire[:-1],wire+b"\0",b"\0"*4+wire[4:]):
                        with self.assertRaises(ValueError):
                            r.decode_ids(bad,len(ids),p,f,ctx)
    def test_sub_bit_and_roundtrip(self):
        ids=bytes([0]*9999+[1])*2;source=raw(ids)
        options=r.candidates(source)
        self.assertTrue(options)
        self.assertTrue(any(x["outer_codec"]==0 and 8*x["entropy_body_bytes"]<len(ids)
                            for _,x in options))
        for wire,info in options:
            self.assertEqual(info["rows"],len(ids))
            self.assertEqual(r.decode(wire,len(source)),source)
            self.assertEqual(r.decode_independent(wire,len(source)),source)
            for fn in (r.decode,r.decode_independent):
                for bad in (wire[:-1],wire+b"\0",bytes([255])+wire[1:],
                            wire[:1]+(r.MAX+1).to_bytes(4,"little")+wire[5:]):
                    with self.assertRaises(ValueError):fn(bad,len(source))
                with self.assertRaises(ValueError):fn(wire,len(source)-1)
        self.assertEqual(r.candidates(raw(bytes(100))),[])
    def test_archive(self):
        ids=bytes([0]*63+[1])*64;source=raw(ids)
        with tempfile.TemporaryDirectory() as tmp:
            src=Path(tmp)/"source.json";dst=Path(tmp)/"source.ghx"
            notes=(b"[0,1,0]",b"[1,1,0]")
            src.write_bytes(b'{"song":{"notes":[{"sectionNotes":['+
                            b",".join(notes[i] for i in ids)+b']}]}}')
            paged.pack(src,dst,"fast",1024,16,False,len(ids),False,True)
            before=dst.read_bytes()
            report=base.evaluate(dst,len(ids),candidate_fn=r.candidates,tag=r.TAG)
            self.assertEqual(report["notes"],len(ids))
            self.assertEqual(report["record_sha256"],hashlib.sha256(source).hexdigest())
            self.assertLessEqual(report["best_bytes"],len(before))
            self.assertEqual(dst.read_bytes(),before)
            self.assertFalse(report["published_archive"])
if __name__=="__main__":unittest.main()
