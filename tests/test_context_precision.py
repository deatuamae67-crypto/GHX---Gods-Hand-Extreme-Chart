import random
import unittest
import ghx
import context_precision_research as r
import context_precision_inverse as independent

class ContextPrecisionTests(unittest.TestCase):
    def test_streams(self):
        rng=random.Random(714)
        for data in (b"x",b"\xff"*5000,b"\0"*4999+b"\x01",bytes(range(256))*5,rng.randbytes(4000),b"abc"*5000):
            for order in r.MODES:
                for precision in r.PRECISIONS:
                    for budget in (2,16):
                        packed=r.encode(data,order,precision,budget)
                        self.assertEqual(r.decode(packed,len(data)),data)
                        self.assertEqual(independent.decode(packed,len(data)),data)
                        for bad in (packed[:-1],packed+b"\0",bytes([0])+packed[1:]):
                            for fn in (r.decode,independent.decode):
                                with self.assertRaises(ValueError):fn(bad,len(data))
    def test_columns(self):
        raw=bytearray()
        for i in range(1000):
            note=b'[0,1,0,"same"]' if i%101 else b'[-0.000,2,1E-20,{"a":"b,c"}]'
            raw.extend(ghx.RECORD.pack(i//500,len(note)));raw.extend(note)
        packed,_=r.columns(bytes(raw))
        self.assertEqual(r.decode_columns(packed,len(raw)),raw)
        self.assertEqual(independent.columns(packed,len(raw)),raw)
        for bad in (packed[:-1],packed+b"\0"):
            for fn in (r.decode_columns,independent.columns):
                with self.assertRaises(ValueError):fn(bad,len(raw))
    def test_context_gain(self):
        # A low-nibble state determines the next byte; all symbols are encoded.
        data=bytes(range(16))*1000
        import precision_research as p
        self.assertLess(len(r.encode(data,1,16,16)),len(p.encode(data,16)))
if __name__=="__main__":unittest.main()
