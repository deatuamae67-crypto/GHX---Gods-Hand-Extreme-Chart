import random
import unittest
import ghx
import ghx_binary as b
import ghx_columns as c
import ghx_ieee as ieee
import validate_ghx as v
from test_binary import make_rows,forced as force_fixed
from test_ieee import forced as force_ieee


def fixtures():
    tokens=[str((i%11) if i%127 else 2**40+i).encode() for i in range(259)]
    tokens+= [b"-1000000000000000000",b"1000000000000000000",b"0.000",b"1.50"]
    # Independent cases: the fixed-point common coefficient must remain bounded.
    for values in (tokens[:259],tokens[259:261],tokens[261:]):
        raw=make_rows(values)
        for numeric in b.numeric_candidates(values,True):
            if numeric[3]==3:yield raw,force_fixed(raw,numeric)
    words=[0,1,(1<<63),0x7fefffffffffffff,0x8000000000000001]
    words += [0x3ff0000000000000+i if i%127 else 0x4010000000000000+i for i in range(259)]
    for style in (0,1):
        tokens=[ieee.render(w,style) for w in words]
        raw=make_rows(tokens)
        for numeric in ieee.candidates(tokens,True):
            if numeric[2]==4:yield raw,force_ieee(raw,numeric)


class PatchedTests(unittest.TestCase):
    def test_chunks_and_exact_cost(self):
        rng=random.Random(921)
        for values in ([0],[2**64-1],[0]*127+[2**64-1],
                       [2**64-1]*128,[rng.getrandbits(64) for _ in range(128)],
                       [rng.randrange(16) if i%47 else 2**40 for i in range(128)]):
            packed=b.patched_chunk(values)
            cur=c.Cursor(packed);self.assertEqual(b.unpatch(cur,len(values),cur.take(1)[0]),values)
            self.assertTrue(cur.done())
            # Exhaustively compare actual encodings with the histogram selection.
            sizes=[]
            for w in range(65):
                extra=bytearray();last=-1;count=0
                for i,x in enumerate(values):
                    if x>>w:c.put(extra,i-last);c.put(extra,x>>w);last=i;count+=1
                n=bytearray();c.put(n,count)
                sizes.append(1+(len(values)*w+7)//8+len(n)+len(extra))
            self.assertEqual(len(packed),min(sizes))
            self.assertEqual(packed[0],sizes.index(min(sizes)))

    def test_exact_forced_and_compatibility(self):
        for raw,packed in fixtures():
            for decode in (ghx.decompress,v.decode):
                self.assertEqual(decode(23,packed,len(raw)),raw)
                for codec in (16,17,18,20,22):
                    with self.assertRaises(ValueError):decode(codec,packed,len(raw))
                for bad in (packed[:-1],packed+b"\0"):
                    with self.assertRaises(ValueError):decode(23,bad,len(raw))

    def test_malformed_patches(self):
        # fixed header scale/style/order/method/factor, followed by one chunk.
        raw=make_rows([b"0"])
        cases=(b"\x41",b"\x01\x80\x00",b"\0\x02",b"\0\x01\x00\x01",
               b"\0\x01\x02\x01",b"\0\x01\x01\x00",
               b"\x3f"+bytes(8)+b"\x01\x01\x02",
               b"\x40"+bytes(8)+b"\x01",
               b"\0\x80\x00",b"\0\x01\x01\x80")
        for chunk in cases:
            payload=force_fixed(raw,b"\0\0\0\3\1"+chunk)
            for decode in (ghx.decompress,v.decode):
                with self.assertRaises(ValueError):decode(23,payload,len(raw))

    def test_profile(self):
        raw=make_rows([str(i%17 if i%127 else 2**40+i).encode() for i in range(512)])
        previous,old=ghx.compress(raw,"v22-absolute")
        codec,payload=ghx.compress(raw,"absolute")
        self.assertLessEqual(previous,22)
        self.assertLessEqual(len(payload),len(old))
        self.assertEqual(v.decode(codec,payload,len(raw)),raw)
        self.assertEqual(ghx.decompress(codec,payload,len(raw)),raw)


if __name__=="__main__":unittest.main()
