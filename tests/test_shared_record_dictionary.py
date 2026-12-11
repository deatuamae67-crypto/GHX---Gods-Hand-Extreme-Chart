import unittest
import ghx
import ghx_paged as paged
import shared_record_dictionary_research as r
import shared_record_dictionary_inverse as inv
from pathlib import Path
import tempfile

def raw(rows):
    return b"".join(ghx.RECORD.pack(s,len(n))+n for s,n in rows)

class SharedDictionary(unittest.TestCase):
    def test_roundtrip(self):
        rows=[(0,b"[0,1,0]"),(2,br'[1e-2,1,-0.00,"\u0041\/"]')]*31
        data=raw(rows)
        for mode in (0,1):
            t=r.Trainer(mode);t.observe(data,0);self.assertEqual(t.bank(16),())
            t.observe(data,1);entries=t.bank(16)
            self.assertEqual(len(entries),2)
            bank=r.encode_bank(mode,entries);self.assertEqual(inv.bank(bank),(mode,entries))
            lookup={v:i for i,v in enumerate(entries)}
            wire,count,width=r.encode_block(data,mode,entries,lookup)
            self.assertEqual((count,width),(62,1))
            for fn in (r.decode_block,inv.block):
                self.assertEqual(fn(wire,len(data),mode,entries),data)
                for bad in (wire[:-1],wire+b"\0",bytes([255])+wire[1:]):
                    with self.assertRaises(ValueError):fn(bad,len(data),mode,entries)
                with self.assertRaises(ValueError):fn(wire,len(data)-1,mode,entries)
            for fn in (r.decode_bank,inv.bank):
                for bad in (bank[:-1],bank+b"\0",bank[:14]+bytes([bank[14]^1])+bank[15:]):
                    with self.assertRaises(ValueError):fn(bad)
            self.assertIsNone(r.encode_block(raw([(0,b"[9,1,0]")]),mode,entries,lookup))
    def test_one_bit_per_record_and_padding(self):
        note=b"[0,1,0]";data=raw([(0,note)]*9);entries=(b"\0"*4+note,)
        body=r.U32.pack(9)+b"\0\0";wire=r.BLOCK.pack(0,len(body))+body
        for fn in (r.decode_block,inv.block):
            self.assertEqual(fn(wire,len(data),0,entries),data)
            for bad in (body[:-1]+b"\x80",body[:-2]+b"\1\0"):
                with self.assertRaises(ValueError):fn(r.BLOCK.pack(0,len(bad))+bad,len(data),0,entries)
    def test_whole_archive_accounting(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/"src";dest=root/"base"
            src.write_text('{"song":{"notes":[{"sectionNotes":['+','.join(['[0,1,0]']*3000)+']}]}}')
            paged.pack(src,dest,"fast",1024,16,False,3000,False,True)
            before=dest.read_bytes();result=r.evaluate(dest,3000)
            self.assertEqual(result["source_bytes"],len(before));self.assertEqual(result["notes"],3000)
            self.assertFalse(result["published_archive"]);self.assertEqual(dest.read_bytes(),before)
            self.assertTrue(result["candidates"])
            for c in result["candidates"]:
                self.assertGreaterEqual(c["bank_bytes"],r.BANK.size+1)
                self.assertGreater(c["archive_bytes"],c["bank_bytes"])
if __name__=="__main__":unittest.main()
