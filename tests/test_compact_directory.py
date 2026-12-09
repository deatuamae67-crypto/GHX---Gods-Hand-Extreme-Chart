"""Exact reframing, compatibility and corruption tests for codec 24."""
import unittest
import zlib
import ghx
import ghx_binary as b
import ghx_columns as c
import validate_ghx as v
from test_patched import fixtures as patch_fixtures
from test_context import forced as force_context,fixture_rows
from test_raw_lzma import forced as force_lzma


def samples():
    raw=fixture_rows(500)
    f=c.transform(raw)
    yield raw,b.encode(raw,f,lambda d:(0,d))
    yield raw,b.encode(raw,f,lambda d:min(((0,d),(1,zlib.compress(d))),key=lambda x:len(x[1])))
    yield raw,force_context(raw)
    yield raw,force_lzma(raw)
    yield from patch_fixtures()


def parse(data):
    cur=c.Cursor(data);rows=cur.var();entries=[]
    for _ in range(5):
        mode,codec=cur.take(2);entries.append((mode,codec,cur.var(),cur.var()))
    return rows,entries,cur.take(len(data)-cur.pos)


def build(rows,entries,body):
    out=bytearray();c.put(out,rows)
    for i,(mode,codec,n,stored,same) in enumerate(entries):
        out.append(mode<<5|codec|(128 if same else 0))
        if i<4:c.put(out,stored)
        if not same:c.put(out,n)
    return bytes(out)+body


class CompactDirectoryTests(unittest.TestCase):
    def test_exact_streams(self):
        for raw,old in samples():
            rows,entries,body=parse(old)
            packed=b.compact_directory(old)
            expected=build(rows,[(m,k,n,s,n==s) for m,k,n,s in entries],body)
            self.assertEqual(packed,expected)
            self.assertTrue(packed.endswith(body))
            self.assertLessEqual(len(packed),len(old)-6)
            for decoder in (ghx.decompress,v.decode):
                self.assertEqual(decoder(24,packed,len(raw)),raw)
                for bad in (packed[:-1],packed+b"\0"):
                    with self.assertRaises(ValueError):decoder(24,bad,len(raw))
    def test_malformed_headers(self):
        raw=fixture_rows(500)
        rows,entries,body=parse(b.encode(raw,c.transform(raw),lambda d:(0,d)))
        entries=[(m,k,n,s,n==s) for m,k,n,s in entries]
        variants=[]
        for idx,replacement in ((0,(3,0,*entries[0][2:])),
                                (0,(0,31,*entries[0][2:])),
                                (0,(0,0,entries[0][2],entries[0][3],False)),
                                (0,(0,0,1,1<<23,True)),
                                (4,(0,0,entries[4][2]+1,entries[4][3],False)),
                                (4,(0,0,entries[4][2],entries[4][3],False))):
            changed=entries.copy();changed[idx]=replacement
            variants.append(build(rows,changed,body))
        variants.extend((b"\0",b"\x80\x00",build(rows,entries,b""),build(rows,entries,body[:-1])))
        for packed in variants:
            for decoder in (ghx.decompress,v.decode):
                with self.assertRaises(ValueError):decoder(24,packed,len(raw))

    def test_profile(self):
        raw=fixture_rows(800)
        previous,old=ghx.compress(raw,"v23-absolute")
        codec,payload=ghx.compress(raw,"absolute")
        self.assertLessEqual(previous,23)
        self.assertLessEqual(len(payload),len(old))
        self.assertEqual(v.decode(codec,payload,len(raw)),raw)
        self.assertEqual(ghx.decompress(codec,payload,len(raw)),raw)

if __name__=="__main__":unittest.main()
