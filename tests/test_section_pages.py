"""Revision 6: exact section metadata, bounded access and malformed pages."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import ghx
import ghx_paged as paged
import ghx_sections as sections
import validate_paged


def fixture(path,n):
    values=[]
    for i in range(n):
        section={"bpm":120,"marker":str(i),"extra":{"value":[i,"á"]}}
        if i%5!=0:section["sectionNotes"]=[[i,0,0],[i,0,0]] if i%7==0 else []
        values.append(section)
    chart={"song":{"keyCount":4,"notes":values},"extra":"root"}
    path.write_text(ghx.encode_json(chart),encoding="utf-8")
    return chart


def rewrite_root(path,mutate):
    data=path.read_bytes();tag,start,n,_=ghx.FOOTER.unpack(data[-52:])
    stored=data[start:start+n];mode,raw=paged.ROOT.unpack_from(stored)
    root=ghx.decode_json(paged.expand(stored[9:],raw,mode));mutate(root)
    stored=paged.envelope(ghx.encode_json(root).encode())
    path.write_bytes(data[:start]+stored+ghx.FOOTER.pack(tag,start,len(stored),ghx.digest(stored)))


class SectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.src=self.root/"source.json"
    def test_roundtrip(self):
        chart=fixture(self.src,137)
        original=self.root/"original.ghx";target=self.root/"paged.ghx";restored=self.root/"flat.ghx"
        n=paged.pack(self.src,original,"fast",256,3,True,1000,False,True)
        self.assertEqual(paged.pack(self.src,target,"fast",256,3,True,1000,section_rows=7),n)
        report=validate_paged.validate(target)
        prior=validate_paged.validate(original)
        self.assertEqual(report["record_sha256"],prior["record_sha256"])
        self.assertEqual(report["section_count"],137)
        with paged.PagedReader(target,cache_pages=2) as r,paged.PagedReader(original) as old:
            self.assertEqual(r.revision,6);self.assertEqual(r.root_chart["song"]["notes"],[])
            self.assertEqual(len(r.sections.cache),0)
            for i in (0,7,136,3,-1):
                self.assertEqual(r.sections[i],old.sections[i])
                self.assertLessEqual(len(r.sections.cache),2)
            with self.assertRaises(IndexError):r.sections[137]
            self.assertEqual(list(r.records()),list(old.records()))
            self.assertEqual(r.chart,old.chart)
            self.assertEqual(r.root_chart["extra"],chart["extra"])
        paged.restore(target,restored)
        self.assertEqual(ghx.verify(restored,self.src),n)
        with self.assertRaises(ValueError):paged.reframe(target,self.root/"reframe.ghx")
    def test_budget(self):
        fixture(self.src,1000)
        base=self.root/"large.ghx";small=self.root/"paged.ghx"
        with patch.dict(os.environ,{"GHX_MAX_MANIFEST_BYTES":"4096"}):
            with self.assertRaises(ValueError):
                paged.pack(self.src,base,"fast",section_rows=None)
            paged.pack(self.src,small,"fast",section_rows=16)
            self.assertEqual(validate_paged.validate(small)["section_count"],1000)
            with paged.PagedReader(small) as r:
                self.assertEqual(r.sections[999]["marker"],"999")
                self.assertLessEqual(len(r.sections.cache),2)
            with self.assertRaises(ValueError):paged.restore(small,self.root/"too-big.ghx")
    def test_empty_and_no_notes(self):
        for n in (0,3):
            fixture(self.src,n)
            dst=self.root/f"empty-{n}.ghx"
            self.assertEqual(paged.pack(self.src,dst,"fast",section_rows=1),0)
            self.assertEqual(validate_paged.validate(dst)["section_count"],n)
            with paged.PagedReader(dst) as r:
                self.assertEqual(list(r.records()),[])
                self.assertEqual(len(r.sections),n)
    def test_corruption(self):
        fixture(self.src,30);dst=self.root/"bad.ghx"
        paged.pack(self.src,dst,"fast",section_rows=3)
        data=dst.read_bytes()
        with paged.PagedReader(dst) as r:
            directory=r.sections.directory;start=r.sections.start
        for offset in (directory,start,len(data)-1):
            broken=bytearray(data);broken[offset]^=1;dst.write_bytes(broken)
            with self.assertRaises(ValueError):validate_paged.validate(dst)
            with self.assertRaises(ValueError):
                with paged.PagedReader(dst) as r:list(r.sections)
        for key,value in (("section_rows",0),("section_count",2**32+1),
                          ("section_count",31),("section_directory",directory+1),
                          ("section_directory_sha256","0"*64)):
            dst.write_bytes(data);rewrite_root(dst,lambda r:r.update({key:value}))
            with self.assertRaises(ValueError):validate_paged.validate(dst)
            with self.assertRaises(ValueError):
                with paged.PagedReader(dst) as r:list(r.sections)
        dst.write_bytes(data)
        rewrite_root(dst,lambda r:r["chart"]["song"].update(notes=[{}]))
        with self.assertRaises(ValueError):validate_paged.validate(dst)
    def test_exact_section_page_digest(self):
        fixture(self.src,40);dst=self.root/"digest.ghx"
        paged.pack(self.src,dst,"fast",section_rows=7)
        h=hashlib.sha256()
        with paged.PagedReader(dst) as r:
            for i in range(r.sections.pages):
                raw=ghx.encode_json(r.sections.page(i)).encode()
                h.update(len(raw).to_bytes(8,"little"));h.update(raw)
        self.assertEqual(h.hexdigest(),validate_paged.validate(dst)["section_page_sha256"])

if __name__=="__main__":unittest.main()
