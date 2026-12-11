import tempfile
from pathlib import Path
import unittest
import ghx
import ghx_paged as paged
import shared_record_dictionary_research as base
import partial_record_dictionary as p
import partial_record_dictionary_inverse as inv

def raw(rows):
    return b"".join(ghx.RECORD.pack(s,len(n))+n for s,n in rows)

class PartialDictionary(unittest.TestCase):
    def test_partial_coverage(self):
        for mode in (0,1):
            notes=[b"[0,1,0]",br'[1e-2,2,-0.00,"\u0041\/"]',b"[5,1,0]",b"[6,1,0]"]
            entries=tuple(base.key_for(0,n,mode) for n in notes[:2])
            lookup={v:i for i,v in enumerate(entries)}
            data=raw([(0,notes[i%4]) for i in range(101)])
            wire,rows,width=p.encode_block(data,mode,entries,lookup)
            self.assertEqual((rows,width),(101,2))
            self.assertIsNone(base.encode_block(data,mode,entries,lookup))
            for fn in (p.decode_block,inv.decode):
                self.assertEqual(fn(wire,len(data),mode,entries),data)
                for bad in (wire[:-1],wire+b"\0",bytes([255])+wire[1:]):
                    with self.assertRaises(ValueError):fn(bad,len(data),mode,entries)
                with self.assertRaises(ValueError):fn(wire,len(data)-1,mode,entries)
            self.assertIsNone(p.encode_block(raw([(0,notes[3])]),mode,entries,lookup))
    def test_literal_padding_and_canonicality(self):
        known=b"\0"*4+b"[0,1,0]";unknown=b"\0"*4+b"[9,1,0]";entries=(known,)
        data=raw([(0,b"[0,1,0]"),(0,b"[9,1,0]")])
        body=p.U32.pack(2)+b"\x02"+p.U32.pack(len(unknown))+unknown
        for fn in (p.decode_block,inv.decode):
            def decode(body):return fn(p.BLOCK.pack(0,len(body))+body,len(data),0,entries)
            self.assertEqual(decode(body),data)
            for bad in (body[:4]+b"\x82"+body[5:],body[:-1],body+b"x",
                        body[:5]+p.U32.pack(len(known))+known):
                with self.assertRaises(ValueError):decode(bad)
    def test_whole_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            src=Path(tmp)/"src";dest=Path(tmp)/"base"
            notes=['[0,1,0]' if i%10 else '[%d,1,0]'%(i+1) for i in range(3000)]
            src.write_text('{"song":{"notes":[{"sectionNotes":['+','.join(notes)+']}]}}')
            paged.pack(src,dest,"fast",1024,16,False,3000,False,True)
            before=dest.read_bytes()
            r=base.evaluate(dest,3000,variants=((base.TAG,base.encode_block),(p.TAG,p.encode_block)))
            self.assertEqual(dest.read_bytes(),before)
            self.assertEqual(r["source_bytes"],len(before));self.assertLessEqual(r["best_bytes"],len(before))
            self.assertEqual({x["tag"] for x in r["candidates"]},{37,38})
            # A final short block may contain only recurring notes. Test
            # exact coverage against each bank and physical block, rather
            # than assuming every block contains an outlier.
            import hashlib
            self.assertEqual(r["notes"],len(notes))
            self.assertEqual(r["record_sha256"],hashlib.sha256(
                raw([(0,n.encode("ascii")) for n in notes])).hexdigest())
            trainers=[base.Trainer(0),base.Trainer(1)]
            with paged.PagedReader(dest) as reader:
                blocks=[]
                for i in range(reader.block_count):
                    codec,n,size,digest,payload=reader.block_payload(i)
                    decoded=reader.decode_payload(codec,payload,size)
                    self.assertEqual(ghx.digest(decoded),digest)
                    blocks.append(tuple(base.local.records(decoded)))
                    for trainer in trainers:trainer.observe(decoded,i)
            expected=[]
            for trainer in trainers:
                seen=set()
                for limit in base.BANK_SIZES:
                    entries=trainer.bank(limit)
                    if not entries or entries in seen:continue
                    seen.add(entries);keys=set(entries)
                    memberships=[tuple(base.key_for(s,n,trainer.mode) in keys
                                       for s,n in block) for block in blocks]
                    expected.append((trainer.mode,len(entries),
                                     sum(all(m) for m in memberships),
                                     sum(any(m) for m in memberships)))
            self.assertTrue(expected)
            self.assertTrue(any(partial>full for _,_,full,partial in expected))
            self.assertEqual(len(r["candidates"]),2*len(expected))
            for (mode,count,full,partial),pair in zip(expected,
                    zip(r["candidates"][::2],r["candidates"][1::2])):
                for candidate,tag,coverage in zip(pair,(37,38),(full,partial)):
                    self.assertEqual((candidate["tag"],candidate["mode"],
                                      candidate["entries"]),(tag,mode,count))
                    stats=candidate["stats"]
                    self.assertEqual(stats.get("covered_blocks",0),coverage)
                    self.assertLessEqual(stats.get("replaced_blocks",0),coverage)
    def test_width_boundary_and_bounded_search(self):
        notes=[("[{},1,0]".format(i)).encode("ascii") for i in range(64)]
        data=raw([(0,n) for n in notes]*3)
        trainer=base.Trainer(0)
        trainer.observe(data,0);trainer.observe(data,1)
        for limit,width in ((63,6),(64,7)):
            entries=trainer.bank(limit)
            self.assertEqual(len(entries),limit)
            wire,count,bits=p.encode_block(data,0,entries,{k:i for i,k in enumerate(entries)})
            self.assertEqual((count,bits),(192,width))
            self.assertEqual(p.decode_block(wire,len(data),0,entries),data)
            self.assertEqual(inv.decode(wire,len(data),0,entries),data)
        for invalid in (0,-1,4097,True,1.5):
            with self.assertRaises(ValueError):trainer.bank(invalid)
        with tempfile.TemporaryDirectory() as tmp:
            src=Path(tmp)/"src";dest=Path(tmp)/"base"
            src.write_bytes(b'{"song":{"notes":[{"sectionNotes":['+
                            b",".join(notes*16)+b']}]}}')
            paged.pack(src,dest,"fast",1024,16,False,1024,False,True)
            variants=((base.TAG,base.encode_block),(p.TAG,p.encode_block))
            original=base.evaluate(dest,1024,variants=variants)
            expanded=base.evaluate(dest,1024,variants=variants,bank_sizes=(16,63,256,4096))
            self.assertLessEqual(expanded["best_bytes"],original["best_bytes"])
            self.assertEqual(expanded["record_sha256"],original["record_sha256"])
            self.assertTrue(any(x["entries"]==63 and x["tag"]==38
                                for x in expanded["candidates"]))
            self.assertTrue(all(x in expanded["candidates"] for x in original["candidates"]))
            for invalid in ((),(63,63),(0,),(4097,),(True,)):
                with self.assertRaises(ValueError):base.evaluate(dest,1024,bank_sizes=invalid)
    def test_mixed_policy_selection(self):
        # Complementary full/partial choices, deterministic ties and
        # validation even for a losing candidate.
        select=base.select_candidate
        self.assertEqual(select(1,b"12345",((37,(b"a",2,1)),(38,(b"bb",2,2))),2),(37,b"a",1))
        self.assertEqual(select(1,b"12345",((37,None),(38,(b"bb",2,2))),2),(38,b"bb",2))
        self.assertEqual(select(1,b"12345",((37,(b"12345",2,1)),(38,None)),2),(1,b"12345",0))
        self.assertEqual(select(1,b"12345",((37,(b"aa",2,1)),(38,(b"bb",2,2))),2),(37,b"aa",1))
        with self.assertRaises(ValueError):
            select(1,b"12345",((37,(b"a",2,1)),(38,(b"bbb",1,2))),2)
        with tempfile.TemporaryDirectory() as tmp:
            src=Path(tmp)/"src";dest=Path(tmp)/"base"
            notes=['[0,1,0]' if i%10 else '[%d,1,0]'%(i+1) for i in range(3000)]
            src.write_text('{"song":{"notes":[{"sectionNotes":['+','.join(notes)+']}]}}')
            paged.pack(src,dest,"fast",1024,16,False,3000,False,True)
            variants=((base.TAG,base.encode_block),(p.TAG,p.encode_block))
            original=base.evaluate(dest,3000,variants=variants)
            hybrid=base.evaluate(dest,3000,variants=variants,mixed=True)
            self.assertEqual(hybrid["record_sha256"],original["record_sha256"])
            self.assertEqual(hybrid["notes"],3000)
            self.assertLessEqual(hybrid["best_bytes"],original["best_bytes"])
            self.assertEqual([x for x in hybrid["candidates"] if x["tag"]!="mixed"],original["candidates"])
            self.assertTrue(any(x["tag"]=="mixed" for x in hybrid["candidates"]))
            for full,partial,mix in zip(hybrid["candidates"][::3],
                    hybrid["candidates"][1::3],hybrid["candidates"][2::3]):
                self.assertEqual(mix["bank_bytes"],full["bank_bytes"])
                self.assertEqual(mix["bank_bytes"],partial["bank_bytes"])
                m=mix["stats"];f=full["stats"];pstats=partial["stats"]
                self.assertGreaterEqual(m.get("covered_blocks",0),max(f.get("covered_blocks",0),pstats.get("covered_blocks",0)))
                self.assertGreaterEqual(m.get("payload_saved_bytes",0),max(f.get("payload_saved_bytes",0),pstats.get("payload_saved_bytes",0)))
                self.assertEqual(m.get("replaced_blocks",0),m.get("selected_tag_37",0)+m.get("selected_tag_38",0))
            with self.assertRaises(ValueError):base.evaluate(dest,3000,mixed=True)
if __name__=="__main__":unittest.main()
