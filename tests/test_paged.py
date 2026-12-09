import json
from pathlib import Path
import tempfile
import unittest
import zlib

import ghx
import ghx_paged as paged
import validate_ghx
import validate_paged


class PagedTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.src=self.root/"source.json"
        self.notes=[[i//3,i%4,i%11,"type-"+str(i%2)] for i in range(100)]
        self.notes[9]=self.notes[8]
        self.src.write_text(json.dumps({"song":{"notes":[
            {"sectionNotes":self.notes[:50],"bpm":120},
            {"sectionNotes":[]},{"sectionNotes":self.notes[50:]}]}}),encoding="utf-8")

    def test_roundtrip(self):
        for indexed in (False,True):
            source,dest,restored=[self.root/f"{indexed}-{x}.ghx" for x in ("source","paged","restored")]
            ghx.pack(self.src,source,"fast",block_size=96,indexed=indexed)
            self.assertEqual(paged.convert(source,dest,3),100)
            self.assertEqual(validate_paged.validate(dest)["actual_notes"],100)
            with ghx.Reader(source) as a,paged.PagedReader(dest,cache_pages=1) as b:
                self.assertEqual(a.chart,b.chart)
                self.assertEqual(b.revision,3)
                self.assertEqual(len(b.cache),0)
                self.assertGreater(b.page_count,1)
                self.assertEqual(b.offsets[-1],a.offsets[-1])
                self.assertEqual(b.offsets[0],a.offsets[0])
                self.assertEqual(len(b.cache),1)
                self.assertEqual(list(b.records()),list(a.records()))
                self.assertEqual(list(b.offsets),a.offsets)
                if indexed:self.assertEqual(list(b.temporal),a.temporal)
                else:self.assertIsNone(b.temporal)
                self.assertEqual(source.read_bytes()[8:a.end],dest.read_bytes()[8:b.end])
            self.assertEqual(paged.restore(dest,restored),100)
            self.assertEqual(ghx.verify(restored,self.src),100)
            self.assertEqual(validate_ghx.validate(restored)["actual_notes"],100)
            with self.assertRaises(ValueError):paged.convert(source,dest)
            with self.assertRaises(ValueError):validate_paged.validate(dest,99)

    def test_compact_page(self):
        rows=[[8,["0","1","2"]],[100,["2","3","4"]],[2**40,["5","6","7"]]]
        raw=paged.compact_page(rows,True)
        for decoder in (paged.decode_page,validate_paged.decode_page):
            self.assertEqual(decoder(raw,8,3,True),rows)
            for bad in (raw[:-1],raw+b"\0",b"PGD1\0",b"PGD1\x80\0"):
                with self.assertRaises(ValueError):decoder(bad,8,3,True)
        raw=b"PGD1"
        for decoder in (paged.decode_page,validate_paged.decode_page):
            self.assertEqual(decoder(raw,8,1,False),[[8]])
        json_page=ghx.encode_json(rows).encode()
        stored,n=paged.encode_page(json_page,True)
        self.assertLessEqual(len(stored),min(len(json_page),len(zlib.compress(json_page,9))))
        self.assertEqual(paged.decode_page(paged.expand(stored,n,len(stored)<n),8,3,True),rows)

    def test_direct_pack(self):
        for indexed in (False,True):
            source,dest,direct=[self.root/f"{indexed}-direct-{x}.ghx" for x in ("source","converted","packed")]
            ghx.pack(self.src,source,"fast",block_size=96,indexed=indexed)
            paged.convert(source,dest,3)
            self.assertEqual(paged.pack(self.src,direct,"fast",96,3,indexed,100),100)
            self.assertEqual(direct.read_bytes(),dest.read_bytes())
            with paged.PagedReader(direct) as reader:
                self.assertEqual(sum(1 for _ in reader.records()),100)
            refused=self.root/f"{indexed}-refused.ghx"
            with self.assertRaises(ValueError):paged.pack(self.src,refused,"fast",96,3,indexed,99)
            self.assertFalse(refused.exists())

    def test_optimize_layouts(self):
        candidates=[]
        for size in (96,192):
            for width in (0,3,16):
                path=self.root/f"candidate-{size}-{width}.ghx"
                if width:paged.pack(self.src,path,"fast",size,width,True,100)
                else:ghx.pack(self.src,path,"fast",size,True,True,100)
                candidates.append((path.stat().st_size,size,width,path))
        size,target,width,path=min(candidates)
        dest=self.root/"opt.ghx"
        report=paged.optimize(self.src,dest,"fast",(192,96),(16,3,0),True,100)
        self.assertEqual((report["bytes"],report["block_size"],report["page_rows"]),(size,target,width))
        self.assertEqual(report["candidates"],6)
        self.assertEqual(dest.read_bytes(),path.read_bytes())
        with self.assertRaises(ValueError):paged.optimize(self.src,dest,"fast",(96,),(0,))
        refused=self.root/"refused-opt.ghx"
        with self.assertRaises(ValueError):paged.optimize(self.src,refused,"fast",(96,),(0,3),True,99)
        self.assertFalse(refused.exists())

    def test_empty(self):
        src=self.root/"empty.json";src.write_text('{"song":{"notes":[]}}')
        a,b,c=[self.root/f"empty-{n}.ghx" for n in range(3)]
        ghx.pack(src,a,"fast",indexed=True)
        self.assertEqual(paged.convert(a,b),0)
        self.assertEqual(validate_paged.validate(b)["actual_notes"],0)
        with paged.PagedReader(b) as r:
            self.assertEqual(len(r.offsets),0)
            self.assertEqual(list(r.records()),[])
        self.assertEqual(paged.restore(b,c),0)
        self.assertEqual(ghx.verify(c,src),0)

    def test_corruption(self):
        a,b=[self.root/f"bad-{n}.ghx" for n in range(2)]
        ghx.pack(self.src,a,"fast",block_size=96,indexed=True)
        paged.convert(a,b,3)
        original=b.read_bytes()
        with paged.PagedReader(b) as r:
            directory=r.directory
            first_page=r.entry(0)[0]
            block_end=r.end
        for offset in (directory,first_page,block_end-1,len(original)-1):
            data=bytearray(original);data[offset]^=1;b.write_bytes(data)
            with self.assertRaises((ValueError,zlib.error)):validate_paged.validate(b)
            with self.assertRaises((ValueError,zlib.error)):
                with paged.PagedReader(b) as r:list(r.records())

    def test_forged_bounds(self):
        # Alter a page with valid hashes and framing, but false temporal bounds.
        a,b=[self.root/f"forged-{n}.ghx" for n in range(2)]
        ghx.pack(self.src,a,"fast",block_size=96,indexed=True)
        paged.convert(a,b,4096)
        with paged.PagedReader(b) as r:
            self.assertEqual(r.page_count,1)
            pos,first,stored_len,raw_len,_=r.entry(0)
            r.file.seek(pos)
            rows=paged.decode_page(paged.expand(ghx.exact_read(r.file,stored_len),raw_len,stored_len<raw_len),first,len(r.offsets),True)
            rows[0][1]=["0","0","0"]
            root=dict(r.manifest)
            prefix=b.read_bytes()[:r.end]
        raw=ghx.encode_json(rows).encode()
        packed=zlib.compress(raw,9)
        stored=packed if len(packed)<len(raw) else raw
        entry=paged.ENTRY.pack(len(prefix),first,len(stored),len(raw),ghx.digest(stored))
        root["directory"]=len(prefix)+len(stored)
        root["directory_sha256"]=ghx.digest(entry).hex()
        payload=paged.envelope(ghx.encode_json(root).encode())
        offset=root["directory"]+len(entry)
        b.write_bytes(prefix+stored+entry+payload+ghx.FOOTER.pack(b"GHP3",offset,len(payload),ghx.digest(payload)))
        with self.assertRaises(ValueError):validate_paged.validate(b)
        with paged.PagedReader(b) as r:
            with self.assertRaises(ValueError):list(r.records())


if __name__=="__main__":unittest.main()
