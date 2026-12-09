"""Revision 7: exact metadata relocation, independent trained notes and selection."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import os
import ghx
import ghx_paged as paged
import ghx_sections as sections
import train_models
import validate_paged
from test_section_pages import rewrite_root
from test_trained import fixture

def stored_source(source,dest,indexed=True,n=3000):
    notes=fixture(source,n)
    # Multiple sections including unused metadata and missing sectionNotes.
    skeletons=[];total=0
    with dest.open("wb") as out,tempfile.TemporaryFile() as pages,tempfile.TemporaryFile() as entries, \
         tempfile.TemporaryFile() as sp,tempfile.TemporaryFile() as se:
        out.write(ghx.HEADER.pack(b"GHX1",6))
        blocks=paged.PageSpool(pages,entries,7,indexed,True)
        meta=sections.SectionSpool(sp,se,3)
        for i,start in enumerate(range(0,n,32)):
            ordinal=2*i
            batch=notes[start:start+32];raw=bytearray();bounds=paged.ghx_index.Bounds()
            section={"marker":str(ordinal),"sectionNotes":batch}
            skeletons.append(section)
            for note in batch:
                b=ghx.encode_json(note).encode();raw+=ghx.RECORD.pack(ordinal,len(b))+b
                if indexed:bounds.add(note)
            blocks.append(out.tell(),bounds.values() if indexed else None)
            paged.write_block(out,0,len(batch),len(raw),ghx.digest(raw),raw,True)
            meta.append(ordinal,{"marker":str(ordinal),"sectionNotes":[]})
            empty={"marker":str(ordinal+1),"unused":"á"}
            skeletons.append(empty);meta.append(ordinal+1,empty);total+=len(batch)
        blocks.finish(out,{"song":{"notes":[]}},total,meta)
    source.write_text(ghx.encode_json({"song":{"notes":skeletons}}),encoding="utf-8")
    return notes

def page_bytes(reader,i):
    reader.file.seek(reader.sections.directory+i*sections.ENTRY.size)
    pos,stored,raw,h=sections.ENTRY.unpack(ghx.exact_read(reader.file,sections.ENTRY.size))
    reader.file.seek(pos)
    return stored,raw,h,ghx.exact_read(reader.file,stored)

class CombinedTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.source=self.root/"chart.json"
    def test_exact_relocation_and_restore(self):
        for indexed in (False,True):
            base=self.root/f"base-{indexed}.ghx";target=self.root/f"target-{indexed}.ghx"
            stored_source(self.source,base,indexed)
            report=train_models.train(base,target,3000)
            self.assertEqual(report["revision"],7)
            self.assertGreater(report["trained_blocks"],0)
            self.assertLess(report["bytes"],report["source_bytes"])
            self.assertEqual(validate_paged.validate(base),validate_paged.validate(target))
            with paged.PagedReader(base) as old,paged.PagedReader(target) as new:
                self.assertEqual(new.revision,7)
                self.assertEqual(new.root_chart,old.root_chart)
                self.assertEqual(len(new.sections),len(old.sections))
                self.assertEqual(len(new.sections.cache),0)
                for i in range(old.sections.pages):
                    self.assertEqual(page_bytes(old,i),page_bytes(new,i))
                self.assertIn(27,[new.block_payload(i)[0] for i in range(new.block_count)])
                for i in (0,new.block_count//2,new.block_count-1):
                    self.assertEqual(list(new.block_records(i)),list(old.block_records(i)))
                self.assertEqual(new.chart,old.chart)
            flat=self.root/f"flat-{indexed}.ghx";paged.restore(target,flat)
            self.assertEqual(ghx.verify(flat,self.source),3000)
            with self.assertRaises(ValueError):paged.reframe(target,self.root/"lost.ghx")
    def test_no_full_metadata_materialization(self):
        base=self.root/"base.ghx";target=self.root/"target.ghx"
        stored_source(self.source,base)
        # Train and validate under a small root budget and actively reject
        # any attempt to access the full chart property.
        with patch.dict(os.environ,{"GHX_MAX_MANIFEST_BYTES":"8192"}):
            with patch.object(paged.PagedReader,"chart",property(lambda _:self.fail("full chart access"))):
                report=train_models.train(base,target,3000)
                self.assertEqual(report["revision"],7)
                self.assertEqual(validate_paged.validate(target),validate_paged.validate(base))
    def test_corruption(self):
        base=self.root/"base.ghx";target=self.root/"target.ghx"
        stored_source(self.source,base);train_models.train(base,target)
        original=target.read_bytes()
        for change in (lambda r:r.update(models=[[1]*256]*5),
                       lambda r:r.update(models=[[16]*256]*5),
                       lambda r:r.update(section_count=r["section_count"]+1),
                       lambda r:r.update(section_directory_sha256="0"*64)):
            target.write_bytes(original);rewrite_root(target,change)
            with self.assertRaises(ValueError):validate_paged.validate(target)
        target.write_bytes(original)
        with paged.PagedReader(target) as r:offset=r.sections.start
        data=bytearray(original);data[offset]^=1;target.write_bytes(data)
        with self.assertRaises(ValueError):validate_paged.validate(target)
    def test_empty_and_search(self):
        self.source.write_text('{"song":{"notes":[]}}')
        base=self.root/"empty.ghx";target=self.root/"fallback.ghx"
        paged.pack(self.source,base,"fast",section_rows=1)
        self.assertEqual(train_models.train(base,target)["revision"],6)
        self.assertEqual(base.read_bytes(),target.read_bytes())
        forced=self.root/"forced.ghx";train_models.train(base,forced,force=True)
        self.assertEqual(validate_paged.validate(forced)["section_count"],0)
        with paged.PagedReader(forced) as r:self.assertEqual(r.revision,7)
        fixture(self.source,100)
        outputs=[]
        for section_width in (0,1,7):
            base=self.root/f"search-{section_width}.ghx"
            paged.pack(self.source,base,"fast",1024,3,True,100,False,bool(section_width),section_width or None)
            outputs.append(base)
            if not section_width:
                compact=self.root/"search-compact.ghx"
                paged.reframe(base,compact);base=compact;outputs.append(base)
            trained=self.root/f"search-trained-{section_width}.ghx"
            train_models.train(base,trained,force=True);outputs.append(trained)
        selected=self.root/"selected.ghx"
        report=paged.optimize(self.source,selected,"fast",[1024],[3],True,100,section_targets=[1,7],train=True)
        self.assertEqual(report["candidates"],7)
        self.assertEqual(report["bytes"],min(p.stat().st_size for p in outputs))
        self.assertIn(selected.read_bytes(),[p.read_bytes() for p in outputs])
if __name__=="__main__":unittest.main()
