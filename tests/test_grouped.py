"""Revision 8: actual grouped files, base-layout roundtrip, corruption."""
from pathlib import Path
import tempfile
import unittest
import ghx
import ghx_paged as paged
import ghx_grouped as grouped
import validate_paged
import train_models

def fixture(path,n=1200):
    notes=[[i*4,i%4,i%32,"x"] for i in range(n)]
    if n>1:notes[1]=notes[0]
    path.write_text(ghx.encode_json({"song":{"notes":[{"sectionNotes":notes},{"sectionNotes":[]}]} }),encoding="utf-8")
    return notes

def make_bases(root,n=1200):
    source=root/"source.json";fixture(source,n)
    for base in (4,6):
        path=root/f"base-{base}.ghx"
        paged.pack(source,path,"fast",128,1,True,n,False,True,1 if base==6 else None)
        yield path
        trained=root/f"base-{base+1}.ghx"
        train_models.train(path,trained,n,force=True)
        yield trained

def verify_pair(source,target,width,n):
    assert validate_paged.validate(source,n)==validate_paged.validate(target,n)
    with paged.PagedReader(source) as a,paged.PagedReader(target) as b:
        assert b.revision==(8 if width else a.base_revision)
        assert b.base_revision==a.base_revision and b.root_chart==a.root_chart and b.models==a.models
        assert b.page_count==a.page_count
        assert (b.grouped.width if b.grouped else 0)==width
        assert a.directory==b.directory
        a.file.seek(8);b.file.seek(8)
        assert a.file.read(a.directory-8)==b.file.read(b.directory-8)
        for i in range(a.page_count):assert a.entry(i)==b.entry(i)
        assert list(a.records(n))==list(b.records(n))
        if a.base_revision>=6:
            assert list(a.sections)==list(b.sections)
        if b.page_count:
            with paged.PagedReader(target,trust_directory=True) as trusted:
                i=b.block_count//2
                assert list(trusted.block_records(i))==list(b.block_records(i))

class GroupedTests(unittest.TestCase):
    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);n=1200
            for source in make_bases(root,n):
                for width in (16,64,256):
                    target=root/f"{source.stem}-{width}.ghx";restored=root/f"{source.stem}-{width}-back.ghx"
                    report=grouped.reframe(source,target,(width,),n,True)
                    self.assertEqual(report["group_width"],width)
                    self.assertEqual(report["bytes"],target.stat().st_size)
                    verify_pair(source,target,width,n)
                    grouped.reframe(target,restored,(0,),n,True)
                    verify_pair(source,restored,0,n)
                    # Corruption in group table or data: both readers reject.
                    with paged.PagedReader(target) as r:
                        directory=r.directory;table=r.grouped.table
                    old=target.read_bytes();bad=root/"bad.ghx"
                    for at in (directory,directory+table):
                        raw=bytearray(old);raw[at]^=1;bad.write_bytes(raw)
                        with self.assertRaises((ValueError,EOFError)):validate_paged.validate(bad,n)
                        with self.assertRaises((ValueError,EOFError)):paged.PagedReader(bad)
                best=root/f"{source.stem}-best.ghx"
                report=grouped.reframe(source,best,max_notes=n)
                self.assertEqual(report["bytes"],min([source.stat().st_size]+[x["bytes"] for x in report["candidates"]]))
                self.assertEqual(validate_paged.validate(best,n),validate_paged.validate(source,n))
                before=best.read_bytes()
                with self.assertRaises(ValueError):grouped.reframe(source,best,max_notes=n)
                self.assertEqual(best.read_bytes(),before)
                missing=root/"refused.ghx"
                with self.assertRaises(ValueError):grouped.reframe(source,missing,max_notes=n-1)
                self.assertFalse(missing.exists())
    def test_direct_training_and_hierarchy(self):
        import ghx_hierarchy as hierarchy
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);n=600;src=root/"source.json";fixture(src,n)
            for base in (4,6):
                original=root/f"original-{base}.ghx";grouped_path=root/f"grouped-{base}.ghx"
                trained=root/f"trained-{base}.ghx"
                paged.pack(src,original,"fast",128,1,True,n,False,True,1 if base==6 else None)
                grouped.reframe(original,grouped_path,(16,),n,True)
                report=train_models.train(grouped_path,trained,n,True)
                self.assertEqual(report["revision"],8)
                self.assertEqual(validate_paged.validate(trained,n),validate_paged.validate(original,n))
                with paged.PagedReader(trained) as r:
                    self.assertEqual((r.revision,r.base_revision,r.grouped.width),(8,base+1,16))
                    self.assertIsNotNone(r.models)
                refused=root/"refused.ghx"
                with self.assertRaises(ValueError):train_models.train(trained,refused,n,True)
                self.assertFalse(refused.exists())
                index=root/f"index-{base}.ghxi";embedded=root/f"embedded-{base}.ghx"
                hierarchy.build(trained,index,n);hierarchy.embed(trained,embedded,n)
                self.assertEqual(hierarchy.verify(trained,index,n),validate_paged.validate(trained,n))
                self.assertEqual(hierarchy.verify(embedded,max_notes=n),validate_paged.validate(trained,n))
                for overlap in (False,True):
                    a=bytearray();b=bytearray()
                    hierarchy.query(trained,index,"0","100",a.extend,trusted=True,overlap=overlap,max_notes=n)
                    hierarchy.query(embedded,None,"0","100",b.extend,trusted=True,overlap=overlap,max_notes=n)
                    self.assertEqual(a,b);self.assertTrue(a)
                restored=root/f"restored-{base}.ghx"
                hierarchy.extract(embedded,restored,n)
                self.assertEqual(trained.read_bytes(),restored.read_bytes())
    def test_empty_and_optimize(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/"empty.json";fixture(source,0)
            base=root/"base.ghx";target=root/"grouped.ghx"
            paged.pack(source,base,"fast",compact_blocks=True)
            grouped.reframe(base,target,(16,),0,True);verify_pair(base,target,16,0)
            fixture(source,300);winner=root/"winner.ghx"
            report=paged.optimize(source,winner,"fast",(128,),(1,),True,300,False,False,True,(1,),True,(16,64))
            # rev3 plus 4 compact/trained base layouts, each with two grouped alternatives.
            self.assertEqual(report["candidates"],13)
            self.assertEqual(validate_paged.validate(winner,300)["actual_notes"],300)
            with paged.PagedReader(winner) as r:
                self.assertEqual(report["revision"],r.revision)
                self.assertEqual(report["base_revision"],r.base_revision)
                self.assertEqual(report["directory_groups"],r.grouped.width if r.grouped else 0)
if __name__=="__main__":unittest.main()
