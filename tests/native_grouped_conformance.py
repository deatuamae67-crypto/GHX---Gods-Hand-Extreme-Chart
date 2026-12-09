"""Cross-language revision 8 actual file conversion and selective queries."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile
import ghx_paged as paged
import ghx_grouped as grouped
import validate_paged
import ghx
import ghx_hierarchy as hierarchy
import train_models
import hashlib
from test_grouped import make_bases,verify_pair,fixture

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("binary",type=Path)
    a=parser.parse_args();binary=a.binary.resolve()
    def run(*args,ok=True):
        p=subprocess.run([str(binary),*map(str,args)],capture_output=True,timeout=180)
        if (p.returncode==0)!=ok:raise AssertionError((args,p.returncode,p.stderr.decode(errors="replace")))
        return p.stdout
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);n=600
        for source in make_bases(root,n):
            expected=run("records",source)
            for width in (16,64,256):
                py=root/f"{source.stem}-{width}-py.ghx";native=root/f"{source.stem}-{width}-native.ghx"
                grouped.reframe(source,py,(width,),n,True)
                info=json.loads(run("reframe-groups",source,native,"--widths",width,"--force","--max-notes",n))
                assert info["bytes"]==native.stat().st_size and info["group_width"]==width
                for target in (py,native):
                    verify_pair(source,target,width,n)
                    assert run("records",target)==expected
                    assert json.loads(run("validate",target))["actual_notes"]==n
                    assert json.loads(run("inspect",target))["revision"]==8
                    with paged.PagedReader(target) as r:
                        block=r.block_count//2;directory=r.directory;table=r.grouped.table
                    assert run("block",target,block)==run("block",source,block)
                    assert run("range",target,0,100)==run("range",source,0,100)
                    bad=root/"bad.ghx";data=bytearray(target.read_bytes());data[directory+table]^=1;bad.write_bytes(data)
                    run("validate",bad,ok=False)
                back=root/f"{source.stem}-{width}-back.ghx"
                run("reframe-groups",py,back,"--widths",0,"--force")
                verify_pair(source,back,0,n)
            original=root/f"{source.stem}-16-py.ghx"
            # Direct edit: retain base layout, group width, model bank and
            # untouched compressed block bytes. Exact ordinal zero replacement.
            plan=root/"plan.json";plan.write_text('{"operations":[{"op":"replace","index":0,"section":0,"note":[-1,2,7,"edited"]}]}')
            edited=root/f"{source.stem}-edited.ghx"
            old_note_size=ghx.RECORD.unpack_from(expected)[1]
            note=b'[-1,2,7,"edited"]'
            edited_raw=ghx.RECORD.pack(0,len(note))+note+expected[8+old_note_size:]
            result=json.loads(run("edit",original,edited,plan,"--profile","fast","--block-size",128))
            assert result["rewritten_source_blocks"]==1 and result["actual_notes"]==n
            assert result["record_sha256"]==hashlib.sha256(edited_raw).hexdigest()
            assert run("records",edited)==edited_raw
            assert validate_paged.validate(edited,n)["record_sha256"]==result["record_sha256"]
            with paged.PagedReader(original) as a,paged.PagedReader(edited) as b:
                assert (b.revision,b.base_revision,b.grouped.width)==(8,a.base_revision,16)
                assert a.models==b.models and a.root_chart==b.root_chart
                assert result["copied_blocks"]==a.block_count-1
                def physical(r,i):
                    start=r.offsets[i];end=r.offsets[i+1] if i+1<r.block_count else r.end
                    r.file.seek(start);return ghx.exact_read(r.file,end-start)
                assert [physical(a,i) for i in range(1,a.block_count)]==[
                    physical(b,i) for i in range(result["new_blocks"],b.block_count)]
            refused=root/"refused.ghx"
            run("edit",original,refused,plan,"--max-notes",n-1,ok=False)
            assert not refused.exists()
            # Direct archive training on untrained revision 8 bases.
            with paged.PagedReader(original) as r:base=r.base_revision
            if base in (4,6):
                native_trained=root/f"{source.stem}-direct-trained.ghx"
                py_trained=root/f"{source.stem}-direct-py-trained.ghx"
                run("train",original,native_trained,"--force","--max-notes",n)
                train_models.train(original,py_trained,n,True)
                for target in (native_trained,py_trained):
                    with paged.PagedReader(target) as r:
                        assert (r.revision,r.base_revision,r.grouped.width)==(8,base+1,16)
                    assert run("records",target)==expected
                    assert validate_paged.validate(target,n)==validate_paged.validate(original,n)
                    run("train",target,refused,"--force",ok=False);assert not refused.exists()
            # GHXI/GHXH from both producers on the freshly edited archive.
            ni=root/f"{source.stem}-native.ghxi";pi=root/f"{source.stem}-python.ghxi"
            ne=root/f"{source.stem}-native-embedded.ghx";pe=root/f"{source.stem}-python-embedded.ghx"
            run("build-hierarchy",edited,ni);hierarchy.build(edited,pi,n)
            run("embed-hierarchy",edited,ne);hierarchy.embed(edited,pe,n)
            for mode in ("range","overlap"):
                truth=run(mode,edited,-1,100)
                for sidecar in (ni,pi):
                    run("verify-hierarchy",edited,sidecar);hierarchy.verify(edited,sidecar,n)
                    assert run("hierarchy-"+mode,edited,sidecar,-1,100,"--trusted-index")==truth
                    actual=bytearray()
                    hierarchy.query(edited,sidecar,"-1","100",actual.extend,trusted=True,overlap=mode=="overlap")
                    assert actual==truth
                for envelope in (ne,pe):
                    run("verify-embedded",envelope);hierarchy.verify(envelope,max_notes=n)
                    assert run("embedded-"+mode,envelope,-1,100,"--trusted-index")==truth
                    actual=bytearray()
                    hierarchy.query(envelope,None,"-1","100",actual.extend,trusted=True,overlap=mode=="overlap")
                    assert actual==truth
            back=root/f"{source.stem}-extracted.ghx";run("extract-hierarchy",pe,back)
            assert back.read_bytes()==edited.read_bytes()
            # The old source's hierarchy cannot be reused after editing.
            old_index=root/f"{source.stem}-old.ghxi";hierarchy.build(original,old_index,n)
            run("verify-hierarchy",edited,old_index,ok=False)
            best=root/f"{source.stem}-best.ghx"
            report=json.loads(run("reframe-groups",source,best))
            assert report["bytes"]==min([source.stat().st_size]+[c["bytes"] for c in report["candidates"]])
            assert run("records",best)==expected
        src=root/"small.json";fixture(src,300);winner=root/"winner.ghx"
        report=json.loads(run("pack",src,winner,"--profile","fast","--page-rows",1,"--block-size",128,
                              "--indexed","--group-targets",16,64,"--section-targets",1,"--train-models"))
        assert report["candidates"]==13
        assert validate_paged.validate(winner,300)["actual_notes"]==300
        print("revision 8 cross-language, full-file search, range and corruption OK",flush=True)
if __name__=="__main__":main()
