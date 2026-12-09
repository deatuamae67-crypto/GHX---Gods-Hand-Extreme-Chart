"""Native-trained encoder, bank normalization, direct writing and full-file selection."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import tempfile
from collections import Counter
import ghx
import ghx_trained
import ghx_paged as paged
import validate_paged
from native_conformance import rows

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("binary",type=Path);p.add_argument("encoder",type=Path)
    a=p.parse_args()
    binary=a.binary.resolve();encoder=a.encoder.resolve()
    def run(*args,ok=True,exe=binary):
        result=subprocess.run([str(exe),*map(str,args)],capture_output=True,timeout=120)
        if (result.returncode==0)!=ok:
            raise AssertionError((args,result.returncode,result.stderr.decode(errors="replace")))
        return result.stdout
    run("--training-overflow",exe=encoder)
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);raw=rows();fixture=root/"raw.bin";fixture.write_bytes(raw)
        output=root/"encoded.bin";run("--trained",fixture,output,exe=encoder)
        data=output.read_bytes();freq=struct.unpack("<1280H",data[:2560])
        models=[list(freq[i:i+256]) for i in range(0,1280,256)]
        _,streams=ghx_trained.columns(raw)
        expected=[]
        for stream in streams:
            hist=Counter(stream);expected.append(ghx_trained.normalize([hist[b] for b in range(256)]))
        assert models==expected
        payload=data[2560:]
        assert ghx_trained.decode(payload,len(raw),models,ghx.decompress)==raw
        source=root/"chart.json";notes=[];expected_raw=bytearray()
        for i in range(4000):
            note=[i*4,i%4,i%16,"type-"+str(i%7)]
            if i==1:note=notes[0]
            notes.append(note)
            token=ghx.encode_json(note).encode()
            expected_raw+=ghx.RECORD.pack(1,len(token))+token
        chart={"song":{"notes":[{"marker":"empty"},{"marker":"data","sectionNotes":notes},
                                {"sectionNotes":[],"marker":"end"}]},"tag":"test"}
        source.write_text(ghx.encode_json(chart),encoding="utf-8")
        original=source.read_bytes()
        for width in (0,2):
            for indexed in (False,True):
                prefix=f"{width}-{indexed}"
                flags=["--profile","fast","--block-size",4096,"--page-rows",5,"--compact-blocks"]
                if width:flags+=["--section-rows",width]
                if indexed:flags+=["--indexed"]
                base=root/f"{prefix}-base.ghx";run("pack",source,base,*flags)
                forced=[]
                for workers in (1,3):
                    dst=root/f"{prefix}-forced-{workers}.ghx"
                    report=json.loads(run("pack",source,dst,*flags,"--workers",workers,"--force-trained"))
                    assert report["revision"]==(7 if width else 5)
                    assert report["actual_notes"]==4000 and report["bytes"]==dst.stat().st_size
                    assert report["source_bytes"]==base.stat().st_size
                    assert report["candidate_bytes"]==dst.stat().st_size
                    assert run("records",dst)==expected_raw
                    assert json.loads(run("validate",dst))["actual_notes"]==4000
                    assert validate_paged.validate(dst)["record_sha256"]==hashlib.sha256(expected_raw).hexdigest()
                    with paged.PagedReader(base) as old,paged.PagedReader(dst) as new:
                        assert old.chart==new.chart and new.indexed==indexed
                        # Independently train from baseline block boundaries.
                        counts=[[0]*256 for _ in range(5)]
                        for i in range(old.block_count):
                            codec,n,size,digest,packed=old.block_payload(i)
                            _,streams=ghx_trained.columns(old.decode_payload(codec,packed,size))
                            for hist,stream in zip(counts,streams):
                                for b,k in Counter(stream).items():hist[b]+=k
                        assert new.manifest["models"]==[ghx_trained.normalize(h) for h in counts]
                    if width:
                        for i in range(2):assert run("section-page",dst,i)==run("section-page",base,i)
                    for mode in ("range","overlap"):
                        assert run(mode,dst,10,100)==run(mode,base,10,100)
                    forced.append(dst)
                assert forced[0].read_bytes()==forced[1].read_bytes()
                winner=root/f"{prefix}-selected.ghx"
                report=json.loads(run("pack",source,winner,*flags,"--train-models"))
                expected=forced[0] if forced[0].stat().st_size<base.stat().st_size else base
                assert report["bytes"]==expected.stat().st_size and winner.read_bytes()==expected.read_bytes()
        assert source.read_bytes()==original
        dest=root/"refused.ghx"
        run("pack",source,dest,"--train-models","--max-notes",3999,ok=False)
        assert not dest.exists()
        run("pack",source,dest,"--train-models","--optimize-layouts",ok=False)
        assert not dest.exists()
        source.write_text('{"song":{"notes":[]}}')
        out=root/"empty.ghx"
        report=json.loads(run("pack",source,out,"--section-rows",1,"--train-models"))
        assert report["revision"]==6 and report["actual_notes"]==0
        out=root/"empty-forced.ghx"
        report=json.loads(run("pack",source,out,"--section-rows",1,"--force-trained"))
        assert report["revision"]==7 and validate_paged.validate(out)["actual_notes"]==0
        with paged.PagedReader(out) as r:assert r.manifest["models"]==[[16]*256]*5
        # Existing archives: force a stored-block baseline so codec 27
        # must actually be exercised, with page payloads copied verbatim.
        from test_combined import stored_source, page_bytes
        from test_section_pages import rewrite_root
        for indexed in (False,True):
            base=root/f"archive-{indexed}.ghx"
            stored_source(source,base,indexed,3000)
            target=root/f"archive-trained-{indexed}.ghx"
            fingerprint=hashlib.sha256(base.read_bytes()).digest()
            report=json.loads(run("train",base,target,"--force","--max-notes",3000))
            assert report["revision"]==7 and report["actual_notes"]==3000
            assert report["bytes"]==target.stat().st_size
            assert validate_paged.validate(base)==validate_paged.validate(target)
            assert run("records",base)==run("records",target)
            assert hashlib.sha256(base.read_bytes()).digest()==fingerprint
            with paged.PagedReader(base) as old,paged.PagedReader(target) as new:
                assert old.chart==new.chart and old.block_count==new.block_count
                assert old.indexed==new.indexed and old.page_rows==new.page_rows
                assert any(new.block_payload(i)[0]==27 for i in range(new.block_count))
                for i in range(new.block_count):
                    old_block=old.block_payload(i);new_block=new.block_payload(i)
                    if new_block[0]!=27:assert old_block==new_block
                    assert old_block[1:4]==new_block[1:4]
                for i in range(old.sections.pages):assert page_bytes(old,i)==page_bytes(new,i)
            selected=root/f"archive-selected-{indexed}.ghx"
            report=json.loads(run("train",base,selected))
            winner=target if target.stat().st_size<base.stat().st_size else base
            assert selected.read_bytes()==winner.read_bytes()
            assert report["bytes"]==winner.stat().st_size
            for mode in ("range","overlap"):
                assert run(mode,base,0,500)==run(mode,target,0,500)
            refused=root/f"archive-refused-{indexed}.ghx"
            run("train",base,refused,"--max-notes",2999,ok=False)
            assert not refused.exists()
            run("train",target,refused,ok=False)
            assert not refused.exists()
            unchanged=target.read_bytes()
            run("train",base,target,ok=False)
            assert target.read_bytes()==unchanged
            bad=root/f"archive-bad-{indexed}.ghx";bad.write_bytes(base.read_bytes())
            rewrite_root(bad,lambda r:r.update(section_directory_sha256="0"*64))
            run("train",bad,refused,ok=False)
            assert not refused.exists()
        # Revision 4 archive, including a noncanonical metadata spelling.
        source.write_text('{"tag":1e9999,"song":{"notes":[{"sectionNotes":[[1,0,0],[1,0,0]]}]}}')
        flat=root/"archive-flat.ghx";run("pack",source,flat,"--profile","fast","--page-rows",5,"--compact-blocks")
        trained=root/"archive-flat-trained.ghx"
        report=json.loads(run("train",flat,trained,"--force"))
        assert report["revision"]==5 and run("records",flat)==run("records",trained)
        assert validate_paged.validate(flat)==validate_paged.validate(trained)
        source.write_text('{"song":{"notes":[]}}')
        empty=root/"archive-empty.ghx";run("pack",source,empty,"--section-rows",1)
        fallback=root/"archive-empty-fallback.ghx"
        report=json.loads(run("train",empty,fallback))
        assert report["revision"]==6 and fallback.read_bytes()==empty.read_bytes()
        forced=root/"archive-empty-forced.ghx"
        report=json.loads(run("train",empty,forced,"--force"))
        assert report["revision"]==7 and validate_paged.validate(forced)["actual_notes"]==0
        # Copying the fallback must not alias the original source inode.
        fallback.write_bytes(b"changed")
        assert run("validate",empty)
    print("Native trained codec, normalization, direct and archive revisions 5/7 and full-file selection OK",flush=True)

if __name__=="__main__":main()
