import random
import unittest
import ghx
import precision_research as r
import precision_inverse as independent

class PrecisionTests(unittest.TestCase):
    def test_exact_streams(self):
        rng=random.Random(712)
        fixtures=[b"x",b"\xff"*10000,b"\0"*9999+b"\x01",bytes(range(256))*10,
                  rng.randbytes(4000),b"abc"*5000]
        for data in fixtures:
            for p in r.PRECISIONS:
                packed=r.encode(data,p)
                self.assertEqual(r.decode(packed,len(data)),data)
                self.assertEqual(independent.decode(packed,len(data)),data)
                self.assertEqual(sum(r.model(data,p).values()),1<<p)
                self.assertGreaterEqual(len(r.model(data,p)),2)
                for bad in (packed[:-1],packed+b"\0",bytes([11])+packed[1:]):
                    for fn in (r.decode,independent.decode):
                        with self.assertRaises(ValueError):fn(bad,len(data))
    def test_columns(self):
        raw=bytearray()
        for i in range(3000):
            note=b'[0,1,0,"same"]' if i%101 else b'[-0.000,2,1E-20,{"a":"b,c"}]'
            raw.extend(ghx.RECORD.pack(i//1500,len(note)));raw.extend(note)
        packed,_=r.columns(bytes(raw))
        self.assertEqual(r.decode_columns(packed,len(raw)),raw)
        self.assertEqual(independent.columns(packed,len(raw)),raw)
        for bad in (packed[:-1],packed+b"\0"):
            for fn in (r.decode_columns,independent.columns):
                with self.assertRaises(ValueError):fn(bad,len(raw))
    def test_skew(self):
        data=b"\0"*100000+b"\1"
        self.assertLess(len(r.encode(data,24)),len(r.encode(data,12)))
if __name__=="__main__":unittest.main()
