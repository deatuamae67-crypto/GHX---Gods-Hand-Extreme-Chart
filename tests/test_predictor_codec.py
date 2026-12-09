"""Production codec 30: exact wire modes and previous-profile comparison."""
import hashlib
from pathlib import Path
import tempfile
import unittest
import ghx
import ghx_columns as c
import ghx_predictor as p
import validate_ghx

def fixture():
    notes=[]
    for i in range(260):
        note=b'[%d,%d,%d,"x"]'%(i**3,i%4,i**2)
        if i in (0,1):note=b'[0,0,0,"same"]'
        if i==15:note=br'[1e9999,0,-0.000,"\u0061"]'
        if i==16:note=b'[0.00001,0,1.00]'
        notes.append(note)
    return b"".join(c.REC.pack(0,len(n))+n for n in notes)

def forced(raw,mode):
    rows=p.parse_rows(raw);lanes=[r[2] for r in rows]
    section=bytearray();tail=bytearray();previous=0
    for r in rows:
        c.put(section,c.signed(r[0]-previous));previous=r[0];c.put_blob(tail,r[4])
    streams=[section,p.numeric_stream([r[1] for r in rows],lanes,mode),
             p.numeric_stream(lanes,lanes,10),p.numeric_stream([r[3] for r in rows],lanes,mode),tail]
    head=bytearray();c.put(head,len(rows))
    for data in streams:head+=p.descriptor(data,0,data)
    return bytes(head+b"".join(streams))

class PredictorCodecTests(unittest.TestCase):
    def test_all_modes(self):
        raw=fixture()
        for mode in p.MODES:
            payload=forced(raw,mode)
            self.assertEqual(ghx.decompress(30,payload,len(raw)),raw)
            self.assertEqual(validate_ghx.decode(30,payload,len(raw)),raw)
            for bad in (payload[:-1],payload+b"\0",bytes([0])+payload[1:]):
                for decode in (ghx.decompress,validate_ghx.decode):
                    with self.assertRaises(ValueError):decode(30,bad,len(raw))
    def test_extreme_residuals(self):
        # Fourth-order histories can exceed int64 even when actual
        # coefficient and signed residual both fit; alternate signs.
        tokens=[b"-1000000000000000000",b"1000000000000000000"]*70
        lanes=[b"0"]*len(tokens)
        with self.assertRaises(ValueError):p.numeric_stream(tokens,lanes,4)
        for mode in (0,1,2,3,10,11):
            s=p.numeric_stream(tokens,lanes,mode)
            self.assertEqual(p.decode_numeric(s,len(tokens),lanes),tokens)
        # 0,0,-1e18,1e18 -> prediction 10e18, residual -9e18 fits.
        tokens=[b"0",b"0",b"-1000000000000000000",b"1000000000000000000",b"1000000000000000000"]
        raw=b"".join(c.REC.pack(0,len(n))+n for n in (b"["+t+b",0,0]" for t in tokens))
        data=forced(raw,4)
        self.assertEqual(ghx.decompress(30,data,len(raw)),raw)
        self.assertEqual(validate_ghx.decode(30,data,len(raw)),raw)
    def test_actual_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/"chart.json";old=root/"old.ghx";new=root/"new.ghx"
            notes=[[i**3,i%4,i**2,"x"] for i in range(300)]
            notes[1]=notes[0]
            src.write_text(ghx.encode_json({"song":{"notes":[{"sectionNotes":notes}]}}))
            ghx.pack(src,old,"v38-absolute")
            ghx.pack(src,new,"absolute")
            self.assertLessEqual(new.stat().st_size,old.stat().st_size)
            self.assertEqual(validate_ghx.validate(old),validate_ghx.validate(new))
            self.assertEqual(ghx.verify(new,src),len(notes))
            with ghx.Reader(new) as r:self.assertEqual(r.block_payload(0)[0],30)
            with ghx.Reader(old) as r:self.assertNotEqual(r.block_payload(0)[0],30)
if __name__=="__main__":unittest.main()
