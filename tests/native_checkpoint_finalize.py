"""Entire native schema-1 checkpoint lifecycle once GXST/GXSI exist."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import ghx_stage
import ghx_stage_index
import validate_paged
import ghx_prefix_resume as resume

def run(binary):
    with tempfile.TemporaryDirectory(prefix="ghx-native-final-") as tmp:
        root=Path(tmp);src=root/"src";stage=root/"stage";index=root/"index"
        note='[-0.000,1,1E-20,{"x":"'+("x"*300)+'"}]'
        src.write_text('{"extra":-0.00,"song":{"name":"x","notes":[{"sectionNotes":['+
                       ','.join([note]*1100)+']},{"other":1E-12},{"sectionNotes":[]}],"bpm":120.000}}',encoding="utf-8")
        built=ghx_stage.build(src,stage,1100);ghx_stage_index.build(src,stage,index,65536,1100)
        for compact,section,group,indexed,adaptive in ((False,None,0,False,False),(True,None,0,True,True),(True,1,0,True,False),(True,2,64,True,True)):
            work=root/"work";dest=root/"out";other=root/"other"
            def call(cmd,*args,ok=True):
                p=subprocess.run([str(binary),cmd,str(src),str(stage),str(index),str(work),*map(str,args)],capture_output=True)
                assert (p.returncode==0)==ok,(cmd,p.stderr[:500])
                return json.loads(p.stdout) if ok else None
            flags=["--profile","fast","--block-size","8192","--page-rows","4","--max-notes","1100"]
            if not compact:flags.append("--noncompact")
            if not indexed:flags.append("--no-index")
            if section:flags+=["--section-rows",str(section)]
            if group:flags+=["--group-width",str(group)]
            if adaptive:flags.append("--adaptive-blocks")
            call("checkpoint-init",*flags)
            call("checkpoint-init",*flags,ok=False)
            call("checkpoint-finalize",dest,ok=False)
            call("checkpoint-advance","--workers",4,"--stop-after-chunks",2)
            call("checkpoint-advance","--workers",1)
            final=call("checkpoint-finalize",dest)
            assert final["record_sha256"]==built["record_sha256"] and final["actual_notes"]==1100
            assert validate_paged.validate(dest,1100)["record_sha256"]==built["record_sha256"]
            prefix=(work/"prefix.bin").read_bytes()
            assert dest.read_bytes().startswith(prefix)
            # Python can finalize the native workspace, and record stream and
            # exact physical prefix match (directory encodings may differ).
            resume.pack(src,stage,index,other,work,"fast",8192,4,indexed,compact,section,group,1100,
                        adaptive=adaptive,native_encoder=binary)
            assert other.read_bytes().startswith(prefix)
            assert validate_paged.validate(other,1100)["record_sha256"]==built["record_sha256"]
            call("checkpoint-finalize",dest,ok=False)
            dest.unlink()
            path=work/"rows.bin";raw=path.read_bytes();path.write_bytes(bytes([raw[0]^1])+raw[1:])
            call("checkpoint-finalize",dest,ok=False);assert not dest.exists()
            path.write_bytes(raw)
            other.unlink();shutil.rmtree(work)
            print(json.dumps({"notes":1100,"group":group,"section_rows":section,"indexed":indexed,"verified":True}),flush=True)
        for p in (src,stage,index):p.unlink()
        src.write_text('{"song":{"notes":[]}}');ghx_stage.build(src,stage,0);ghx_stage_index.build(src,stage,index,max_notes=0)
        call("checkpoint-init","--max-notes",0,"--section-rows",1,"--group-width",16)
        assert call("checkpoint-finalize",dest)["actual_notes"]==0
        assert validate_paged.validate(dest,0)["actual_notes"]==0
if __name__=="__main__":run(Path(sys.argv[1]).resolve())
