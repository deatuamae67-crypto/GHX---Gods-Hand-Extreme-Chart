import hashlib
from pathlib import Path
import tempfile
import unittest
import ghx
import ghx_paged as paged
import layered_record_dictionary_research as r
import record_dictionary_research as base

def raw(rows):
    return b"".join(ghx.RECORD.pack(s,len(n))+n for s,n in rows)

class LayeredDictionary(unittest.TestCase):
    def test_symbol_metrics(self):
        for rows,distinct,width in (([(0,b"[0,1,0]")]*100,1,1),
                ([(0,b"[0,1,0]"),(0,b"[1,1,0]")]*50,2,1),
                ([(i,b"[0,1,0]") for i in range(3)]*40,3,2)):
            m=r.symbol_metrics(raw(rows))
            self.assertEqual(m["rows"],len(rows))
            self.assertEqual(m["distinct"],distinct)
            self.assertEqual(m["explicit_id_bits"],len(rows)*width)
            body,_,_,_=base.body(raw(rows),0)
            self.assertEqual(m["body_bytes"],len(body))
            if distinct==1:self.assertEqual(m["empirical_zero_order_bits"],0)
            if distinct==2:self.assertEqual(m["empirical_zero_order_bits"],len(rows))
        m=r.symbol_metrics(raw([(0,b"[0,1,0]")]*99+[(0,b"[1,1,0]")]))
        self.assertGreater(m["empirical_zero_order_bits"],0)
        self.assertLess(m["empirical_zero_order_bits"],m["explicit_id_bits"])
    def test_explicit_bit_and_direct_access(self):
        for rows in ([(0,b"[0,1,0]")]*513,
                     [(i%2,b"[0,1,0]") for i in range(513)],
                     [(i%3,b"[0,1,0]") for i in range(513)]):
            source=raw(rows);options=r.candidates(source)
            self.assertTrue(options)
            for wire,info in options:
                self.assertEqual(info["rows"],len(rows))
                self.assertEqual(r.decode(wire,len(source)),source)
                self.assertEqual(r.decode_independent(wire,len(source)),source)
                view=r.DictionaryView(wire)
                self.assertEqual(view.rows,len(rows))
                self.assertEqual(view.width,info["bits_per_id"])
                self.assertEqual([view.record_at(i) for i in range(view.rows)],rows)
                if info["mode"]==0 and len(set(rows))<=2:self.assertEqual(view.width,1)
                for i in (-1,len(rows),True,1.5):
                    with self.assertRaises(IndexError):view.record_at(i)
    def test_layer_bounds_and_corruption(self):
        source=raw([(0,b"[0,1,0]")]*4096)
        for wire,_ in r.candidates(source):
            for decoder in (r.decode,r.decode_independent):
                for bad in (wire[:-1],wire+b"\0",bytes([255])+wire[1:],
                            wire[:2]+bytes([255])+wire[3:],
                            wire[:3]+(r.MAX+1).to_bytes(4,"little")+wire[7:]):
                    with self.assertRaises(ValueError):decoder(bad,len(source))
                with self.assertRaises(ValueError):decoder(wire,len(source)-1)
    def test_ordered_double_layer(self):
        # Exercise the actual two-layer inverse even if the ordinary
        # search rejects a second layer as larger for a given fixture.
        import random
        rng=random.Random(921)
        # One valid, explicit record per row, chosen from two keys.
        # Compress an ID stream with many local runs.
        rows=[(0,b"[0,1,0]" if rng.randrange(8) else b"[1,1,0]") for _ in range(8192)]
        source=raw(rows);body,_,_,_=base.body(source,0)
        first=r.compress(body,1)
        self.assertLess(len(first),len(body))
        for c in r.CODECS:
            second=r.compress(first,c)
            if len(second)>=len(first):continue
            wire=r.HEADER.pack(0,1,c,len(body),len(first))+second
            self.assertEqual(r.decode(wire,len(source)),source)
            self.assertEqual(r.decode_independent(wire,len(source)),source)
        # A low-level DEFLATE of a large explicit zero ID stream has
        # repetitive compressed bytes. Force a real double-layer frame.
        import zlib
        source=raw([(0,b"[0,1,0]")]*100000)
        body,_,_,_=base.body(source,0)
        first=zlib.compress(body,1);second=zlib.compress(first,9)
        self.assertLess(len(second),len(first))
        self.assertLess(len(first),len(body))
        wire=r.HEADER.pack(0,1,1,len(body),len(first))+second
        self.assertEqual(r.decode(wire,len(source)),source)
        self.assertEqual(r.decode_independent(wire,len(source)),source)
        view=r.DictionaryView(wire)
        self.assertEqual(view.record_at(99999),(0,b"[0,1,0]"))
    def test_complete_archive_accounting(self):
        with tempfile.TemporaryDirectory() as tmp:
            src=Path(tmp)/"source.json";dst=Path(tmp)/"source.ghx"
            note=b"[0,1,0]";n=2048
            src.write_bytes(b'{"song":{"notes":[{"sectionNotes":['+b",".join([note]*n)+b']}]}}')
            paged.pack(src,dst,"fast",1024,16,False,n,False,True)
            before=dst.read_bytes()
            report=base.evaluate(dst,n,candidate_fn=r.candidates,tag=r.TAG)
            self.assertEqual(report["record_sha256"],hashlib.sha256(raw([(0,note)]*n)).hexdigest())
            self.assertEqual(report["notes"],n)
            self.assertLessEqual(report["best_bytes"],len(before))
            self.assertFalse(report["published_archive"])
            self.assertEqual(dst.read_bytes(),before)
if __name__=="__main__":unittest.main()
