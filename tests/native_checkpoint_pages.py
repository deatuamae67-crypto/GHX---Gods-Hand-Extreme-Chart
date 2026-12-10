"""Native schema-2 lifecycle and cross-language checkpoint compatibility."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import ghx_stage
import ghx_stage_index
import ghx_prefix_resume as resume
import validate_paged

def run(binary):
    with tempfile.TemporaryDirectory(prefix="ghx-native-pages-") as tmp:
        root=Path(tmp);src=root/"src";stage=root/"stage";index=root/"index"
        sections=[]
        for i in range(13):
            notes=['[-0.000,1,1E-20,"'+("x"*300)+'"]']*(0 if i%4==0 else 200)
            sections.append('{"sectionNotes":['+','.join(notes)+'],"padding":"'+("y"*12000)+'"}')
        src.write_text('{"song":{"notes":['+','.join(sections)+']}}')
        built=ghx_stage.build(src,stage,2000);ghx_stage_index.build(src,stage,index,65536,2000)
        for compact,section,group,indexed,adaptive in ((False,None,0,False,False),(True,3,64,True,True)):
            work=root/"work";dest=root/"out";other=root/"other"
            def call(cmd,*args,ok=True):
                p=subprocess.run([str(binary),cmd,str(src),str(stage),str(index),str(work),*map(str,args)],capture_output=True)
                assert (p.returncode==0)==ok,(cmd,p.stderr[:500])
                return json.loads(p.stdout) if ok else None
            flags=["--profile","fast","--block-size","8192","--page-rows","5","--max-notes","2000","--persist-pages"]
            if not compact:flags.append("--noncompact")
            if not indexed:flags.append("--no-index")
            if section:flags+=["--section-rows",str(section)]
            if group:flags+=["--group-width",str(group)]
            if adaptive:flags.append("--adaptive-blocks")
            call("checkpoint-init",*flags)
            call("checkpoint-advance","--workers",4,"--stop-after-chunks",4)
            state=json.loads((work/"state.json").read_text())
            assert state["config"]["prefix_schema"]==2 and state["pages"]["files"]["block_pages"][0]>0
            keys=["prefix","rows",*resume.PAGE_FILES]
            for key in keys:
                with (work/(key+".bin")).open("ab") as f:f.write(b"tail")
            recovered=call("checkpoint-advance","--workers",2,"--stop-after-chunks",1)
            assert recovered["tail_bytes"]==4*len(keys) and recovered["recovered_chunks"]==4
            call("checkpoint-finalize",dest,ok=False)
            call("checkpoint-advance","--workers",1)
            state=json.loads((work/"state.json").read_text())
            assert state["pages"]["sections"]==13
            final=call("checkpoint-finalize",dest)
            assert final["record_sha256"]==built["record_sha256"]
            assert validate_paged.validate(dest,2000)["record_sha256"]==built["record_sha256"]
            prefix=(work/"prefix.bin").read_bytes()
            # Complete native pages are physically reused in the final archive.
            data=dest.read_bytes();pages=(work/"block_pages.bin").read_bytes()
            assert data.startswith(prefix+pages)
            # Python may finish the same workspace; page encoding choices may differ.
            resume.pack(src,stage,index,other,work,"fast",8192,5,indexed,compact,section,group,2000,
                        adaptive=adaptive,persist_pages=True,native_encoder=binary)
            assert validate_paged.validate(other,2000)["record_sha256"]==built["record_sha256"]
            dest.unlink()
            path=work/"block_pages.bin";raw=path.read_bytes();path.write_bytes(bytes([raw[0]^1])+raw[1:])
            call("checkpoint-finalize",dest,ok=False);assert not dest.exists()
            path.write_bytes(raw)
            other.unlink();shutil.rmtree(work)
            print(json.dumps({"schema":2,"section_rows":section,"group":group,"verified":True}),flush=True)
if __name__=="__main__":run(Path(sys.argv[1]).resolve())
