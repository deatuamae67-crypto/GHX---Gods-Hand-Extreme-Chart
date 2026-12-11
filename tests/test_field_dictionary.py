import unittest
import ghx
import field_dictionary_research as r
import field_dictionary_inverse as inv

def records(rows):
    return b"".join(ghx.RECORD.pack(s,len(n))+n for s,n in rows)

class FieldDictionary(unittest.TestCase):
    def test_roundtrip(self):
        for rows in (
            [(0,b"[0,1,0]")]*1001,
            [(i//7,("[%d,%d,0]"%(i%5,i%3)).encode()) for i in range(777)],
            [(0,br'[1e-2,1,-0.00,"\u0041\/",{"x":"a,b"}]'),(2,b"[0,1,0]"),(2,b"[0,1,0]")],
            [(0,b"[0,1,0]")],
        ):
            raw=records(rows);options=r.candidates(raw)
            self.assertEqual(len(options),6)
            for data,info in options:
                self.assertEqual(info["rows"],len(rows));self.assertGreaterEqual(info["bits_per_id"],5)
                for fn in (r.decode,inv.decode):
                    self.assertEqual(fn(data,len(raw)),raw)
                    for bad in (data[:-1],data+b"\0",bytes([2])+data[1:]):
                        with self.assertRaises(ValueError):fn(bad,len(raw))
                    with self.assertRaises(ValueError):fn(data,len(raw)-1)
    def test_single_value_still_has_id_bits(self):
        data,rows,width=r.body(records([(0,b"[0,1,0]")]*9),0)
        self.assertEqual((rows,width),(9,5))
        self.assertEqual(len(data),4+5*(4+4+2)+4+1+1+1)
        for mode in (0,1):
            body,_,_=r.body(records([(0,b"[0,1,0]")]*9),mode)
            bad=body[:-1]+bytes([body[-1]|128])
            payload=r.OUTER.pack(mode,0,len(bad))+bad
            for fn in (r.decode,inv.decode):
                with self.assertRaises(ValueError):fn(payload,9*15)
if __name__=="__main__":unittest.main()
