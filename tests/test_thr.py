from decimal import Decimal
import json
from pathlib import Path
import struct
import tempfile
import unittest
import zipfile

import ghx
import ghx_thr as thr
import validate_ghx


def fixture(path,method=8,extras=0,broken=False):
    # Independent numbered TBL v1 fixture: 2 sections, one empty,
    # 3 individual records, including a duplicate and an exact sustain.
    header=lambda tag,w,n,first=0:struct.pack("<4sHHddII",tag,1,w,n,first,0,0)
    notes=struct.pack("<dfHH",0.125,0.5,2,1)*2+struct.pack("<dfHH",0.1,0.0,7,0)
    sections=struct.pack("<dIIddII",0,0,16,0,0,0,0)
    sections+=struct.pack("<dIIddII",0,3,16|1|256|512,4,120,0,0)
    metadata={"song":{"song":"fixture","format":"psych_v1","keyCount":4,"bpm":120},
              "tbl":{"format":1,"minReader":1,"parts":[{"prefix":"","noteCount":3,
              "notesPerFile":2,"noteFiles":2,"sectionCount":2,"keyCount":4,
              "types":[None,"Custom"],"extras":extras,"exactLengths":1}]}}
    with zipfile.ZipFile(path,"w",compression=method) as z:
        z.writestr("fixture-metadata.json",json.dumps(metadata))
        z.writestr("notes/sections.bin",header(b"TBLS",40,2)+sections)
        z.writestr("notes/notes-00000.bin",header(b"TBLN",16,2)+notes[:32])
        z.writestr("notes/notes-00001.bin",header(b"TBLN",16,1,1 if broken else 2)+notes[32:])
        z.writestr("notes/lengths.bin",header(b"TBLL",16,1)+struct.pack("<dd",2,0.1))
        z.writestr("fixture-events.json",'{"song":{"events":[[1,[["x","a","b"]]]]}}')


class ThrTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)

    def test_import_export_exact(self):
        for method in (0,8,14):
            a,b,c,d=[self.root/f"{method}-{n}" for n in ("in.thr","a.ghx","out.thr","b.ghx")]
            fixture(a,method)
            self.assertEqual(thr.import_thr(a,b,profile="fast",block_size=64,indexed=True),3)
            self.assertEqual(validate_ghx.validate(b)["actual_notes"],3)
            with ghx.Reader(b) as reader:
                records=list(reader.records())
                chart=reader.chart
            self.assertEqual(records,[(1,[Decimal("0.125"),2,Decimal("0.5"),"Custom"])]*2+
                             [(1,[Decimal.from_float(0.1),7,Decimal.from_float(0.1)])])
            self.assertEqual(chart["song"]["events"],[[1,[["x","a","b"]]]])
            self.assertEqual(thr.export_thr(b,c,per_file=1,method=method),3)
            self.assertEqual(thr.import_thr(c,d,profile="fast"),3)
            with ghx.Reader(d) as reader:
                self.assertEqual(list(reader.records()),records)
                self.assertEqual(reader.chart,chart)

    @unittest.skipIf(ghx.zstd is None,"optional Zstandard not installed")
    def test_zstd_zip64(self):
        src,a,b,c=[self.root/x for x in ("zstd-input.thr","a.ghx","zstd-output.thr","b.ghx")]
        fixture(src)
        thr.import_thr(src,a,profile="fast")
        self.assertEqual(thr.export_thr(a,b,per_file=2,method=93),3)
        with zipfile.ZipFile(b) as z:
            self.assertTrue(all(i.compress_type==93 for i in z.infolist()))
        self.assertEqual(thr.import_thr(b,c,profile="fast",indexed=True),3)
        with ghx.Reader(a) as old, ghx.Reader(c) as new:
            self.assertEqual(list(old.records()),list(new.records()))
            self.assertEqual(old.chart,new.chart)

    def test_filter_boundary(self):
        # Independently verify the first delta and the reset at row 65536.
        raw=b"".join(struct.pack("<QII",i*3,0x11223344,i) for i in range(65537))
        encoded=thr.planes(raw,16)
        self.assertEqual(encoded[0],0)
        self.assertEqual(encoded[1],3)
        self.assertEqual(encoded[65536],0)
        self.assertEqual(struct.unpack_from("<Q",encoded,65536*16)[0],65536*3)
        self.assertEqual(thr.planes(encoded,16,True),raw)

    def test_reject_unsupported_and_inconsistent(self):
        src,dest=self.root/"in.thr",self.root/"out.ghx"
        for options in ({"extras":1},{"broken":True}):
            fixture(src,**options)
            with self.assertRaises(ValueError):
                thr.import_thr(src,dest,profile="fast")
            self.assertFalse(dest.exists())
        fixture(src)
        with self.assertRaises(ValueError):
            thr.import_thr(src,dest,max_notes=2)
        self.assertFalse(dest.exists())

    def test_export_precision_and_fields(self):
        src=self.root/"in.json"
        for i,note in enumerate(("[0.1,0,0]","[0,0,0,null]","[0,0,0,0]","[0,0,0,\"x\",true]")):
            src.write_text('{"song":{"notes":[{"sectionNotes":['+note+']}]}}')
            ghx_path=self.root/f"{i}.ghx"
            ghx.pack(src,ghx_path,"fast")
            dest=self.root/f"{i}.thr"
            with self.assertRaises(ValueError):
                thr.export_thr(ghx_path,dest)
            self.assertFalse(dest.exists())

    def test_empty(self):
        src,a,b=self.root/"empty.json",self.root/"empty.ghx",self.root/"empty.thr"
        src.write_text('{"song":{"notes":[{"sectionNotes":[]}]}}')
        ghx.pack(src,a,"fast")
        self.assertEqual(thr.export_thr(a,b),0)
        self.assertEqual(thr.import_thr(b,self.root/"empty2.ghx",profile="fast"),0)


if __name__=="__main__":
    unittest.main()
