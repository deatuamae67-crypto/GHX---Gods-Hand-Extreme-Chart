import hashlib
from pathlib import Path
import random
import tempfile
import unittest
import ghx
import ghx_paged as paged
import record_dictionary_research as base
import multisymbol_entropy_research as r

def raw(ids):
    out=bytearray()
    for i in ids:
        note=("[%d,1,0]"%i).encode()
        out+=ghx.RECORD.pack(0,len(note))+note
    return bytes(out)

class MultiSymbolEntropy(unittest.TestCase):
    def test_normalization_and_roundtrip(self):
        rng=random.Random(921)
        for k in (3,17,256):
            ids=bytes(list(range(k))+[rng.randrange(k) for _ in range(4096)])
            for p in r.PRECISIONS:
                for c in (1,4):
                    models=r.train(ids,k,p,c)
                    self.assertTrue(all(min(f)>0 and sum(f)==1<<p for f in models))
                    stream=r.encode_ids(ids,p,models)
                    self.assertEqual(r.decode_ids(stream,len(ids),p,models),ids)
                    for bad in (stream[:-1],stream+b"\0",b"\0"*4+stream[4:]):
                        with self.assertRaises(ValueError):r.decode_ids(bad,len(ids),p,models)
    def test_exact_and_sub_bit(self):
        ids=[0,1,2]+[0]*9997
        source=raw(ids)
        options=r.candidates(source)
        self.assertTrue(options)
        self.assertTrue(any(m["outer_codec"]==0 and 8*m["entropy_body_bytes"]<len(ids) for _,m in options))
        for wire,m in options:
            self.assertEqual(m["distinct"],3)
            for fn in (r.decode,r.decode_independent):
                self.assertEqual(fn(wire,len(source)),source)
                for bad in (wire[:-1],wire+b"\0",bytes([255])+wire[1:],
                            wire[:1]+(r.MAX+1).to_bytes(4,"little")+wire[5:]):
                    with self.assertRaises(ValueError):fn(bad,len(source))
                with self.assertRaises(ValueError):fn(wire,len(source)-1)
        self.assertEqual(r.candidates(raw([0]*100)),[])
        self.assertEqual(r.candidates(raw([0,1]*100)),[])
        self.assertEqual(r.candidates(raw(range(257))),[])
    def test_archive(self):
        ids=[0,1,2]+[0,0,1,2]*256
        with tempfile.TemporaryDirectory() as tmp:
            src=Path(tmp)/"source.json";dst=Path(tmp)/"source.ghx"
            src.write_bytes(b'{"song":{"notes":[{"sectionNotes":['+
                            b",".join(("[%d,1,0]"%i).encode() for i in ids)+b']}]}}')
            paged.pack(src,dst,"fast",1024,16,False,len(ids),False,True)
            before=dst.read_bytes()
            report=base.evaluate(dst,len(ids),candidate_fn=r.candidates,tag=r.TAG)
            self.assertEqual(report["record_sha256"],hashlib.sha256(raw(ids)).hexdigest())
            self.assertEqual(report["notes"],len(ids))
            self.assertLessEqual(report["best_bytes"],len(before))
            self.assertFalse(report["published_archive"])
            self.assertEqual(dst.read_bytes(),before)
if __name__=="__main__":unittest.main()
