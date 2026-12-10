import struct
import unittest
import ghx
import record_dictionary_research as r
import record_dictionary_inverse as inverse

def raw(rows):
    return b"".join(ghx.RECORD.pack(section,len(note))+note for section,note in rows)

class RecordDictionary(unittest.TestCase):
    def test_roundtrip(self):
        for rows in (
            [(0,b"[0,1,0]")]*1001,
            [(i//7,("[%d,%d,0]"%(i%5,i%3)).encode()) for i in range(777)],
            [(0,br'[1e-2,1,-0.00,"\u0041\/"]'),(2,b"[0,1,0]"),(2,b"[0,1,0]")],
            [(0,b"[0,1,0]")],
        ):
            data=raw(rows);options=r.candidates(data)
            self.assertTrue(options)
            for payload,info in options:
                self.assertEqual(info["rows"],len(rows))
                self.assertGreaterEqual(info["bits_per_id"],1)
                self.assertEqual(r.decode(payload,len(data)),data)
                self.assertEqual(inverse.decode(payload,len(data)),data)
    def test_explicit_bit_per_identical_note(self):
        data=raw([(0,b"[0,1,0]")]*1001)
        body,rows,count,w=r.body(data,0)
        self.assertEqual((rows,count,w),(1001,1,1))
        self.assertEqual(len(body),8+4+4+7+126)
        self.assertEqual(body[-126:],bytes(126))
    def test_corruption(self):
        data=raw([(0,b"[0,1,0]")]*9)
        for payload,_ in r.candidates(data):
            for bad in (payload[:-1],payload+b"\0",bytes([2])+payload[1:]):
                for fn in (r.decode,inverse.decode):
                    with self.assertRaises((ValueError,TypeError)):fn(bad,len(data))
            for fn in (r.decode,inverse.decode):
                with self.assertRaises(ValueError):fn(payload,len(data)-1)
        body,_,_,_=r.body(data,0)
        for bad in (body[:-1]+b"\x80",body[:-2]+b"\x01"+body[-1:],
                    struct.pack("<II",9,2)+body[8:]):
            payload=r.OUTER.pack(0,0,len(bad))+bad
            for fn in (r.decode,inverse.decode):
                with self.assertRaises(ValueError):fn(payload,len(data))
if __name__=="__main__":unittest.main()
