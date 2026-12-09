"""Cross-language revision 3 conformance with forced encodings and tampering."""
from decimal import Decimal
import json
from pathlib import Path
import random
import struct
import subprocess
import sys
import tempfile
from unittest.mock import patch
import zlib

import ghx
import ghx_paged as paged
import validate_paged


def main():
    binary=Path(sys.argv[1]).resolve()
    def run(*args,ok=True):
        result=subprocess.run([str(binary),*map(str,args)],capture_output=True,timeout=60)
        if (result.returncode==0)!=ok:
            raise RuntimeError(f"unexpected result {args}: {result.stderr!r}")
        return result.stdout
    def forced_encoding(binary_page,compressed):
        def encode(raw,indexed):
            if binary_page:raw=paged.compact_page(ghx.decode_json(raw),indexed)
            packed=zlib.compress(raw,9)
            if compressed and len(packed)<len(raw):return packed,len(raw)
            return raw,len(raw)
        return encode

    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);src=root/"source.json"
        rng=random.Random(921)
        notes=[[rng.randrange(-1000,1000),rng.randrange(8),rng.randrange(-50,300),"typed"] for _ in range(500)]
        notes[5]=notes[4]
        src.write_text(json.dumps({"song":{"notes":[{"sectionNotes":notes[:250]},
            {"sectionNotes":[]},{"sectionNotes":notes[250:]}]}}),encoding="utf-8")
        expected=[]
        for i,note in enumerate(notes):
            section=0 if i<250 else 2
            data=ghx.encode_json(note).encode()
            expected.append((note,struct.pack("<II",section,len(data))+data))
        records=b"".join(x[1] for x in expected)
        for indexed in (False,True):
            for binary_page in (False,True):
                for compressed in (False,True):
                    path=root/f"{indexed}-{binary_page}-{compressed}.ghx"
                    with patch.object(paged,"encode_page",forced_encoding(binary_page,compressed)):
                        assert paged.pack(src,path,"fast",1024,3,indexed,500)==500
                    with paged.PagedReader(path) as r:
                        assert r.page_count>1
                        assert r.block_count>3
                        for page in range(r.page_count):
                            pos,first,stored,raw,_=r.entry(page)
                            r.file.seek(pos)
                            data=paged.expand(ghx.exact_read(r.file,stored),raw,stored<raw)
                            assert data.startswith(b"PGD1")==binary_page
                        blocks=r.block_count
                        for i in (0,blocks//2,blocks-1):
                            raw=b"".join(struct.pack("<II",section,len(data))+data
                                  for section,note in r.block_records(i)
                                  for data in [ghx.encode_json(note).encode()])
                            assert run("block",path,i)==raw
                    assert json.loads(run("validate",path))["actual_notes"]==500
                    assert json.loads(run("inspect",path))["revision"]==3
                    assert run("records",path)==records
                    assert validate_paged.validate(path)["actual_notes"]==500
                    for begin,end in ((-200,300),(0,1),(-1000,1000),(20,20),(2000,3000)):
                        for mode in ("range","overlap"):
                            want=b"".join(raw for n,raw in expected if begin<end and n[0]<end and
                                (n[0]>=begin or (mode=="overlap" and n[0]+max(0,n[2])>begin)))
                            assert run(mode,path,begin,end)==want
                            assert run(mode,path,begin,end,"--trusted-index")==want
                    run("validate",path,"--max-notes",499,ok=False)
                    run("range",path,10,0,ok=False)
                    run("block",path,blocks,ok=False)
                    print("native paged",indexed,binary_page,compressed,"OK",flush=True)
        # Compact physical blocks across page boundaries, with full hashes.
        for indexed in (False,True):
            path=root/f"compact-py-{indexed}.ghx"
            paged.pack(src,path,"fast",256,3,indexed,500,False,True)
            assert run("records",path)==records
            assert json.loads(run("inspect",path))["revision"]==4
            assert json.loads(run("validate",path))["actual_notes"]==500
            with paged.PagedReader(path) as r:
                for i in (0,2,3,r.block_count-1):
                    raw=b"".join(struct.pack("<II",sec,len(data))+data for sec,note in r.block_records(i)
                                 for data in [ghx.encode_json(note).encode()])
                    assert run("block",path,i)==raw
                original=path.read_bytes();end=r.end
            for begin,stop in ((-200,300),(0,1),(2000,3000)):
                for mode in ("range","overlap"):
                    want=b"".join(raw for n,raw in expected if n[0]<stop and
                        (n[0]>=begin or (mode=="overlap" and n[0]+max(0,n[2])>begin)))
                    assert run(mode,path,begin,stop)==want
                    assert run(mode,path,begin,stop,"--trusted-index")==want
            for offset,val in ((8,255),(9,0),(9,128),(end-1,original[end-1]^1)):
                bad=bytearray(original);bad[offset]=val;path.write_bytes(bad)
                run("validate",path,ok=False)
            path.write_bytes(original)
            run("validate",path,"--max-notes",499,ok=False)
            outputs=[]
            for workers in (1,3):
                dst=root/f"compact-cpp-{indexed}-{workers}.ghx"
                flags=["--profile","fast","--page-rows",3,"--block-size",256,"--compact-blocks","--workers",workers]
                if indexed:flags.append("--indexed")
                run("pack",src,dst,*flags)
                assert validate_paged.validate(dst)["actual_notes"]==500
                assert run("records",dst)==records
                outputs.append(dst)
            assert outputs[0].read_bytes()==outputs[1].read_bytes()
        run("pack",src,root/"bad-compact.ghx","--compact-blocks",ok=False)
        candidates=[]
        for compact in (False,True):
            dst=root/f"header-choice-{compact}.ghx"
            flags=["--profile","fast","--indexed","--page-rows",3,"--block-size",256]
            if compact:flags.append("--compact-blocks")
            run("pack",src,dst,*flags)
            candidates.append((dst.stat().st_size,compact,dst))
        size,compact,winner=min(candidates)
        selected=root/"header-selected.ghx"
        report=json.loads(run("pack",src,selected,"--profile","fast","--indexed","--page-rows",3,
                              "--block-size",256,"--optimize-headers"))
        assert (report["bytes"],report["revision"])==(size,4 if compact else 3)
        assert selected.read_bytes()==winner.read_bytes()
        print("native revision 4 compact blocks, Python parity and corruption OK",flush=True)
        from test_trained import raw_archive,replace_bank
        import train_models
        # Force stored source to guarantee use of the new trained codec.
        for indexed in (False,True):
            source=root/f"trained-source-{indexed}.ghx";target=root/f"trained-{indexed}.ghx"
            # Single section for the fixture.
            raw_archive(source,notes,rows=8,indexed=indexed)
            result=train_models.train(source,target,500,force=True)
            assert result["trained_blocks"]>0
            wanted=b"".join(struct.pack("<II",0,len(data))+data for note in notes
                            for data in [ghx.encode_json(note).encode()])
            assert run("records",target)==wanted
            assert json.loads(run("validate",target))["actual_notes"]==500
            assert json.loads(run("inspect",target))["revision"]==5
            with paged.PagedReader(target) as reader:
                for i in (0,reader.block_count//2,reader.block_count-1):
                    assert run("block",target,i)==b"".join(struct.pack("<II",0,len(data))+data
                          for note in notes[i*8:(i+1)*8] for data in [ghx.encode_json(note).encode()])
                bank=reader.models
            for mode in ("range","overlap"):
                want=b"".join(struct.pack("<II",0,len(data))+data for note in notes
                    if note[0]<300 and (note[0]>=-200 or (mode=="overlap" and note[0]+max(0,note[2])>-200))
                    for data in [ghx.encode_json(note).encode()])
                assert run(mode,target,-200,300)==want
                if indexed:assert run(mode,target,-200,300,"--trusted-index")==want
            original=target.read_bytes()
            for bad in (bank[:-1],[[1]*256]*5,[[16]*256]*5):
                target.write_bytes(original);replace_bank(target,bad)
                run("validate",target,ok=False)
        print("native revision 5 trained model bank, selective access and invalid bank OK",flush=True)
        # Revision 6: section pages are independent of note pages.
        from test_section_pages import fixture as section_fixture,rewrite_root
        import hashlib
        section_src=root/"section-source.json"
        chart=section_fixture(section_src,137)
        for indexed in (False,True):
            target=root/f"section-paged-{indexed}.ghx"
            n=paged.pack(section_src,target,"fast",256,3,indexed,1000,section_rows=7)
            report=validate_paged.validate(target,1000)
            inspection=json.loads(run("inspect",target))
            assert inspection["revision"]==6 and inspection["sections"]==137
            assert inspection["section_pages"]==20 and inspection["section_rows"]==7
            assert json.loads(run("validate",target))["actual_notes"]==n
            assert hashlib.sha256(run("records",target)).hexdigest()==report["record_sha256"]
            with paged.PagedReader(target) as reader:
                for i in (0,19,3,1):
                    assert ghx.decode_json(run("section-page",target,i))==reader.sections.page(i)
                for i in (0,reader.block_count-1):
                    expected_block=b"".join(struct.pack("<II",sec,len(data))+data
                          for sec,note in reader.block_records(i) for data in [ghx.encode_json(note).encode()])
                    assert run("block",target,i)==expected_block
                wanted=b"".join(struct.pack("<II",sec,len(data))+data
                    for sec,note in reader.records() if 20<=note[0]<100
                    for data in [ghx.encode_json(note).encode()])
                assert run("range",target,20,100)==wanted
                assert run("overlap",target,20,100)==wanted
                if indexed:assert run("range",target,20,100,"--trusted-index")==wanted
                directory=reader.sections.directory
                reader.file.seek(directory)
                unused_page=struct.unpack("<Q",reader.file.read(8))[0]
            run("section-page",target,20,ok=False)
            run("validate",target,"--max-notes",n-1,ok=False)
            original=target.read_bytes()
            # First page contains no note-bearing sections. Full validation
            # must reject it even if no record ever refers to it.
            for offset in (unused_page,directory,len(original)-1):
                bad=bytearray(original);bad[offset]^=1;target.write_bytes(bad)
                run("validate",target,ok=False)
            target.write_bytes(original)
            rewrite_root(target,lambda r:r.update(section_count=138))
            run("validate",target,ok=False)
            target.write_bytes(original)
            rewrite_root(target,lambda r:r["chart"]["song"].update(notes=[{}]))
            run("validate",target,ok=False)
        # Entirely empty archives, with/without unused section metadata.
        for count in (0,3):
            section_fixture(section_src,count)
            target=root/f"section-empty-{count}.ghx"
            paged.pack(section_src,target,"fast",section_rows=1)
            assert json.loads(run("validate",target))["actual_notes"]==0
            assert json.loads(run("inspect",target))["sections"]==count
            assert run("records",target)==b""
        print("native revision 6 section paging, selective access, temporal queries and corruption OK",flush=True)
        # Native revision 6 streaming writer: compare independently decoded
        # records and all section metadata with the original JSON.
        from unittest.mock import patch as env_patch
        import os
        chart=section_fixture(section_src,137)
        for indexed in (False,True):
            source_archive=root/f"section-reference-{indexed}.ghx"
            paged.pack(section_src,source_archive,"fast",256,3,indexed,1000,section_rows=7)
            expected_report=validate_paged.validate(source_archive)
            expected_bytes=run("records",source_archive)
            outputs=[]
            for workers in (1,3):
                target=root/f"section-native-{indexed}-{workers}.ghx"
                flags=["--profile","fast","--block-size",256,"--page-rows",3,"--section-rows",7,"--workers",workers]
                if indexed:flags.append("--indexed")
                assert json.loads(run("pack",section_src,target,*flags))["actual_notes"]==expected_report["actual_notes"]
                report=validate_paged.validate(target)
                assert report["record_sha256"]==expected_report["record_sha256"]
                assert report["section_count"]==137
                assert run("records",target)==expected_bytes
                with paged.PagedReader(target) as reader:
                    assert reader.revision==6
                    assert reader.root_chart["extra"]==chart["extra"]
                    for i,section in enumerate(chart["song"]["notes"]):
                        expected=dict(section)
                        if "sectionNotes" in expected:expected["sectionNotes"]=[]
                        assert reader.sections[i]==expected
                outputs.append(target)
            assert outputs[0].read_bytes()==outputs[1].read_bytes()
        # Explicit section paging can be combined with block/segment search.
        choices=[]
        for size in (256,1024):
            path=root/f"section-search-{size}.ghx"
            run("pack",section_src,path,"--profile","fast","--indexed","--section-rows",7,"--block-size",size)
            choices.append((path.stat().st_size,size,path))
        size,target,winner=min(choices)
        selected=root/"section-selected.ghx"
        report=json.loads(run("pack",section_src,selected,"--profile","fast","--indexed","--section-rows",7,
                              "--optimize-blocks",1024,256))
        assert (report["revision"],report["bytes"],report["block_size"])==(6,size,target)
        assert selected.read_bytes()==winner.read_bytes()
        section_fixture(section_src,1000)
        refused=root/"flat-budget-refused.ghx";small=root/"section-budget.ghx"
        with env_patch.dict(os.environ,{"GHX_MAX_MANIFEST_BYTES":"4096"}):
            run("pack",section_src,refused,"--profile","fast","--compact-blocks","--page-rows",256,ok=False)
            assert not refused.exists()
            run("pack",section_src,small,"--profile","fast","--section-rows",16)
            assert validate_paged.validate(small)["section_count"]==1000
            assert json.loads(run("inspect",small))["sections"]==1000
        for flags in (("--section-rows",0),("--section-rows",4097),
                      ("--section-rows",7,"--optimize-layouts"),("--section-rows",7,"--optimize-headers")):
            target=root/"section-invalid.ghx";run("pack",section_src,target,*flags,ok=False)
            assert not target.exists()
        # Invalid metadata on an unused section must cause rollback.
        section_src.write_text('{"song":{"notes":[{"marker":tru}]}}',encoding="utf-8")
        target=root/"section-invalid-meta.ghx"
        run("pack",section_src,target,"--section-rows",1,ok=False)
        assert not target.exists()
        section_src.write_text('{"song":{"notes":[]}}',encoding="utf-8")
        target=root/"section-native-empty.ghx"
        assert json.loads(run("pack",section_src,target,"--section-rows",1))["actual_notes"]==0
        assert validate_paged.validate(target)["section_count"]==0
        print("native revision 6 writer, metadata budget, rollback, exact records and deterministic workers OK",flush=True)
        from test_combined import stored_source
        for indexed in (False,True):
            base=root/f"combined-base-{indexed}.ghx";target=root/f"combined-{indexed}.ghx"
            stored_source(section_src,base,indexed,500)
            result=train_models.train(base,target,500,force=True)
            assert result["revision"]==7 and result["trained_blocks"]>0
            assert validate_paged.validate(base)==validate_paged.validate(target)
            assert run("records",target)==run("records",base)
            assert json.loads(run("validate",target))["actual_notes"]==500
            assert json.loads(run("inspect",target))["revision"]==7
            with paged.PagedReader(target) as reader:
                for i in (0,reader.sections.pages-1):
                    assert run("section-page",target,i)==run("section-page",base,i)
                for i in (0,reader.block_count-1):assert run("block",target,i)==run("block",base,i)
            for mode in ("range","overlap"):
                assert run(mode,target,0,500)==run(mode,base,0,500)
                if indexed:assert run(mode,target,0,500,"--trusted-index")==run(mode,base,0,500)
            original=target.read_bytes()
            rewrite_root(target,lambda r:r.update(models=[[16]*256]*5))
            run("validate",target,ok=False)
            target.write_bytes(original)
            rewrite_root(target,lambda r:r.update(section_directory_sha256="0"*64))
            run("validate",target,ok=False)
        # A native-written revision 6 source has a potentially different
        # JSON spelling. Training must preserve its section page bytes.
        source=root/"section-native-True-1.ghx";target=root/"combined-native-source.ghx"
        train_models.train(source,target,1000,force=True)
        assert validate_paged.validate(source)==validate_paged.validate(target)
        with paged.PagedReader(target) as r:
            for i in range(r.sections.pages):assert run("section-page",target,i)==run("section-page",source,i)
        print("native revision 7 trained blocks and exact section relocation OK",flush=True)
        # Direct native writes, independent Python validation, deterministic workers.
        for indexed in (False,True):
            for width in (1,3,256):
                paths=[]
                for workers in (1,3):
                    path=root/f"native-{indexed}-{width}-{workers}.ghx"
                    flags=["--profile","fast","--block-size",1024,"--page-rows",width,"--workers",workers]
                    if indexed:flags.append("--indexed")
                    assert json.loads(run("pack",src,path,*flags))["actual_notes"]==500
                    assert validate_paged.validate(path)["actual_notes"]==500
                    assert run("records",path)==records
                    with paged.PagedReader(path) as r:
                        assert r.page_rows==width and r.indexed==indexed
                        assert r.chart==ghx.DECODER.decode('{"song":{"notes":[{"sectionNotes":[]},{"sectionNotes":[]},{"sectionNotes":[]}]}}')
                        assert len(list(r.records()))==500
                    paths.append(path)
                assert paths[0].read_bytes()==paths[1].read_bytes()
        # Exhaustively compare the exact finite search space.
        candidates=[]
        for target in (256,1024):
            for width in (0,64,256,1024):
                path=root/f"search-{target}-{width}.ghx"
                flags=["--profile","fast","--indexed","--block-size",target]
                flags+=["--page-rows",width] if width else ["--compressed-manifest"]
                run("pack",src,path,*flags)
                candidates.append((path.stat().st_size,target,width,path))
        size,target,width,path=min(candidates)
        dest=root/"optimized.ghx"
        report=json.loads(run("pack",src,dest,"--profile","fast","--indexed",
                             "--optimize-blocks",1024,256,"--optimize-layouts"))
        assert (report["bytes"],report["block_size"],report["page_rows"])==(size,target,width)
        assert dest.read_bytes()==path.read_bytes()
        assert run("records",dest)==records
        refused=root/"refused.ghx"
        run("pack",src,refused,"--page-rows",3,"--max-notes",499,ok=False)
        assert not refused.exists()
        run("pack",src,refused,"--page-rows",0,ok=False)
        run("pack",src,refused,"--page-rows",3,"--optimize-layouts",ok=False)
        run("pack",src,dest,"--page-rows",3,ok=False)
        assert dest.read_bytes()==path.read_bytes()
        print("native paged writer, 12 deterministic outputs and 8 layout candidates OK",flush=True)
        # A larger fixture exercises actual midpoint candidates.
        from test_segment import fixture
        segsrc=root/"seg-source.json";fixture(segsrc)
        candidates=[]
        baseline=None
        for width in (0,64,256,1024):
            for adaptive in (False,True):
                path=root/f"segment-{width}-{adaptive}.ghx"
                flags=["--profile","fast","--indexed","--block-size",16384]
                flags+=["--page-rows",width] if width else ["--compressed-manifest"]
                if adaptive:flags.append("--adaptive-blocks")
                run("pack",segsrc,path,*flags)
                assert json.loads(run("validate",path))["actual_notes"]==1200
                actual=run("records",path)
                if baseline is None:baseline=actual
                else:assert actual==baseline
                if width:assert validate_paged.validate(path)["actual_notes"]==1200
                else:
                    import validate_ghx
                    assert validate_ghx.validate(path)["actual_notes"]==1200
                candidates.append((path.stat().st_size,width,adaptive,path))
        size,width,adaptive,winner=min(candidates)
        dest=root/"seg-opt.ghx"
        report=json.loads(run("pack",segsrc,dest,"--profile","fast","--indexed","--block-size",16384,
                              "--optimize-layouts","--optimize-segments"))
        assert (report["bytes"],report["page_rows"],report["adaptive"])==(size,width,adaptive)
        assert dest.read_bytes()==winner.read_bytes()
        parallel=root/"seg-parallel.ghx";single=root/"seg-single.ghx"
        for workers,path in ((1,single),(3,parallel)):
            run("pack",segsrc,path,"--profile","fast","--indexed","--block-size",16384,
                "--page-rows",3,"--adaptive-blocks","--workers",workers)
        assert parallel.read_bytes()==single.read_bytes()
        run("pack",segsrc,root/"bad-seg.ghx","--adaptive-blocks","--optimize-segments",ok=False)
        print("native adaptive segmentation and full-layout comparison OK",flush=True)
        path=root/"corruption.ghx"
        paged.pack(src,path,"fast",1024,3,True,500)
        original=path.read_bytes()
        with paged.PagedReader(path) as r:
            first_page=r.entry(0)[0];directory=r.directory;end=r.end
        for offset in (first_page,directory,end-1,len(original)-1):
            data=bytearray(original);data[offset]^=1;path.write_bytes(data)
            run("validate",path,ok=False)
        path.unlink()
        # Forge an internally hashed page with false bounds.
        paged.pack(src,path,"fast",1024,4096,True,500)
        with paged.PagedReader(path) as r:
            pos,first,stored,raw,_=r.entry(0)
            r.file.seek(pos)
            rows=paged.decode_page(paged.expand(ghx.exact_read(r.file,stored),raw,stored<raw),
                                   first,r.block_count,True)
            rows[0][1]=["0","0","0"]
            meta=dict(r.manifest);prefix=path.read_bytes()[:r.end]
        data=ghx.encode_json(rows).encode()
        stored,n=paged.encode_page(data,True)
        entry=paged.ENTRY.pack(len(prefix),first,len(stored),n,ghx.digest(stored))
        meta["directory"]=len(prefix)+len(stored);meta["directory_sha256"]=ghx.digest(entry).hex()
        payload=paged.envelope(ghx.encode_json(meta).encode())
        offset=meta["directory"]+len(entry)
        path.write_bytes(prefix+stored+entry+payload+ghx.FOOTER.pack(b"GHP3",offset,len(payload),ghx.digest(payload)))
        run("validate",path,ok=False)
        run("range",path,2000,3000,ok=False)
        run("block",path,0,ok=False)
        empty=root/"empty.json";empty.write_text('{"song":{"notes":[]}}')
        archive=root/"empty.ghx";paged.pack(empty,archive,"fast")
        assert json.loads(run("validate",archive))["actual_notes"]==0
        assert run("range",archive,0,1)==b""
        native_empty=root/"native-empty.ghx"
        run("pack",empty,native_empty,"--page-rows",256,"--indexed")
        assert validate_paged.validate(native_empty)["actual_notes"]==0
        assert run("records",native_empty)==b""
        print("native paged corruption, false bounds, budgets and empty archive OK",flush=True)

if __name__=="__main__":main()
