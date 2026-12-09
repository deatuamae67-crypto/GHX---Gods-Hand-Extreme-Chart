"""Verify selective native editing independently across every GHX revision."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import tempfile
import ghx
import ghx_paged
import validate_ghx
import validate_paged
from test_combined import page_bytes

def records(raw):
    pos=0
    while pos<len(raw):
        section,n=ghx.RECORD.unpack_from(raw,pos)
        assert 0<n<=ghx.MAX_NOTE and pos+8+n<=len(raw)
        yield section,raw[pos:pos+8+n]
        pos+=8+n
    assert pos==len(raw)

def token(section,note):
    data=note.encode("utf-8")
    return ghx.RECORD.pack(section,len(data))+data

def physical(reader):
    for i in range(len(reader.offsets)):
        start=reader.offsets[i]
        end=reader.offsets[i+1] if i+1<len(reader.offsets) else reader.end
        reader.file.seek(start)
        yield ghx.exact_read(reader.file,end-start)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary",type=Path);args=parser.parse_args()
    binary=args.binary.resolve()
    def run(*args,ok=True):
        p=subprocess.run([str(binary),*map(str,args)],capture_output=True,timeout=120)
        if (p.returncode==0)!=ok:raise AssertionError((args,p.returncode,p.stderr.decode(errors="replace")))
        return p.stdout
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);source=root/"source.json";plan=root/"plan.json"
        chart={"song":{"notes":[{"sectionNotes":[[i*4,i%4,0,"a"] for i in range(60)]},
              {"unused":"metadata"}, {"sectionNotes":[[i*3,i%4,1,"b"] for i in range(40)]},
              {"sectionNotes":[],"marker":"end"}]},"tag":"µ"}
        chart["song"]["notes"][0]["sectionNotes"][1]=chart["song"]["notes"][0]["sectionNotes"][0]
        source.write_text(ghx.encode_json(chart),encoding="utf-8")
        for rev in range(1,8):
            base=root/f"base-{rev}.ghx";target=root/f"edit-{rev}.ghx"
            flags=["--profile","fast","--block-size",128]
            if rev>=2:flags+=["--indexed"]
            if rev>=3:flags+=["--page-rows",3]
            if rev>=4:flags+=["--compact-blocks"]
            if rev>=6:flags+=["--section-rows",2]
            if rev in (5,7):flags+=["--force-trained"]
            run("pack",source,base,*flags)
            original=base.read_bytes();raw=run("records",base);rows=list(records(raw))
            assert len(rows)==100 and rows[0]==rows[1]
            reader_type=ghx.Reader if rev<=2 else ghx_paged.PagedReader
            with reader_type(base) as old:
                assert old.revision==rev
                old_blocks=list(physical(old))
                counts=[old.block_payload(i)[1] for i in range(len(old.offsets))]
                boundary=counts[0]
                assert boundary<60 and len(counts)>4
                # Insertions before an original ordinal preserve plan order.
                # A block-boundary insert belongs to the following source block.
                operations=[
                    {"op":"insert","index":boundary,"section":0,"note":[999,2,0,"first"]},
                    {"op":"delete","index":1},
                    {"op":"replace","index":70,"section":2,"note":[-1,3,7,"replacement"]},
                    {"op":"insert","index":boundary,"section":0,"note":[999,2,0,"first"]},
                    {"op":"insert","index":100,"section":3,"note":[10000,0,0]}]
                plan.write_text(json.dumps({"operations":operations}),encoding="utf-8")
                edited=list(r[1] for r in rows)
                edited[70]=token(2,'[-1,3,7,"replacement"]')
                inserted=token(0,'[999,2,0,"first"]')
                edited[boundary:boundary]=[inserted,inserted]
                del edited[1]
                edited.append(token(3,"[10000,0,0]"))
                expected=b"".join(edited)
                touched=set();start=0
                for i,count in enumerate(counts):
                    if any(start<=j<start+count for j in (1,boundary,70)):touched.add(i)
                    start+=count
                report=json.loads(run("edit",base,target,plan,"--profile","fast","--block-size",128))
                assert report["source_notes"]==100 and report["actual_notes"]==102
                assert report["copied_blocks"]==len(old_blocks)-len(touched)
                assert report["rewritten_source_blocks"]==len(touched)
                assert report["record_sha256"]==hashlib.sha256(expected).hexdigest()
                assert run("records",target)==expected
                assert json.loads(run("validate",target))["actual_notes"]==102
                validator=validate_ghx.validate if rev<=2 else validate_paged.validate
                assert validator(target)["actual_notes"]==102
                with reader_type(target) as new:
                    assert new.revision==rev and new.chart==old.chart
                    assert new.temporal is None if rev==1 else new.temporal is not None
                    if rev in (5,7):assert new.manifest["models"]==old.manifest["models"]
                    if rev>=6:
                        for i in range(old.sections.pages):assert page_bytes(old,i)==page_bytes(new,i)
                    surviving=[block for i,block in enumerate(old_blocks) if i not in touched]
                    after=iter(physical(new))
                    for block in surviving:
                        assert any(b==block for b in after),"unchanged physical block missing"
                    assert len(new.offsets)==report["copied_blocks"]+report["new_blocks"]
                assert base.read_bytes()==original
                unchanged=target.read_bytes();run("edit",base,target,plan,ok=False)
                assert target.read_bytes()==unchanged
                # Empty plan is a no-recompression operation, including trained blocks.
                plan.write_text('{"operations":[]}')
                noop=root/f"noop-{rev}.ghx"
                report=json.loads(run("edit",base,noop,plan,"--profile","fast"))
                assert report["new_blocks"]==report["rewritten_source_blocks"]==0
                with reader_type(noop) as new:assert list(physical(new))==old_blocks
                assert run("records",noop)==raw
                print("native edit revision",rev,"OK",flush=True)
        base=root/"base-7.ghx";refused=root/"refused.ghx"
        bad_plans=[
            '{"operations":[{"op":"delete","index":100}]}',
            '{"operations":[{"op":"delete","index":0},{"op":"replace","index":0,"section":0,"note":[1,0,0]}]}',
            '{"operations":[{"op":"insert","index":0,"section":1,"note":[1,0,0]}]}',
            '{"operations":[{"op":"replace","index":0,"section":2,"note":[1,0,0]}]}',
            '{"operations":[{"op":"insert","index":0,"section":0,"note":[1,0.5,0]}]}',
            '{"operations":[{"op":"delete","index":0,"index":1}]}',
            '{"operations":[{"op":"delete","index":0,}]}',
            '{"operations":[{"op":"delete","index":0},]}',
            '{"operations":[],"extra":0}',
            '{"operations":[]} garbage']
        for bad in bad_plans:
            plan.write_text(bad,encoding="utf-8");run("edit",base,refused,plan,ok=False)
            assert not refused.exists()
        plan.write_text('{"operations":[{"op":"insert","index":100,"section":3,"note":[1,0,0]}]}')
        run("edit",base,refused,plan,"--max-notes",100,ok=False);assert not refused.exists()
        # Exact lexical note representation, including escaped strings and
        # extreme numeric spellings on an unindexed archive.
        source.write_text('{"song":{"notes":[{"sectionNotes":[]}]}}')
        empty=root/"empty.ghx";run("pack",source,empty,"--section-rows",1)
        plan.write_text(r'{"operations":[{"op":"insert","index":0,"section":0,"note":[1e9999, 0, -0.000, "\u0061"]}]}')
        filled=root/"filled.ghx";run("edit",empty,filled,plan,"--profile","fast")
        assert run("records",filled)==token(0,r'[1e9999,0,-0.000,"\u0061"]')
        plan.write_text('{"operations":[{"op":"delete","index":0}]}')
        emptied=root/"emptied.ghx";run("edit",filled,emptied,plan,"--profile","fast")
        assert run("records",emptied)==b"" and validate_paged.validate(emptied)["actual_notes"]==0
        # Corrupt source blocks must not publish even if the plan is empty.
        broken=root/"broken.ghx";data=bytearray(base.read_bytes());data[12]^=1;broken.write_bytes(data)
        plan.write_text('{"operations":[]}')
        run("edit",broken,refused,plan,ok=False);assert not refused.exists()
    print("All seven revisions: selective editing, exact notes and metadata, rejection and rollback OK",flush=True)
if __name__=="__main__":main()
