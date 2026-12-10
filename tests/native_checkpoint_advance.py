"""Advance real indexed Python-created schema-1 workspaces entirely in native code."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from unittest.mock import patch
import ghx_stage
import ghx_stage_index as si
import ghx_prefix_resume as resume
import validate_paged

def run(binary):
    with tempfile.TemporaryDirectory(prefix="ghx-native-advance-") as tmp:
        root=Path(tmp);src=root/"src";stage=root/"stage";index=root/"index"
        empty='{"sectionNotes":[],"padding":"'+("x"*70000)+'"}'
        note='[-0.000,1,1E-20,"'+("y"*300)+'"]'
        src.write_text('{"song":{"notes":['+empty+',{"sectionNotes":['+','.join([note]*1600)+']},'+empty+']}}',encoding="utf-8")
        built=ghx_stage.build(src,stage,1600);report=si.build(src,stage,index,65536,1600)
        for compact,section,group,adaptive in ((False,None,0,False),(True,1,64,True)):
            work=root/"work";clone=root/"clone";dest=root/"out";reference=root/"reference"
            args=(src,stage,index,dest,work,"fast",8192,4,True,compact,section,group,1600)
            opts=dict(adaptive=adaptive,native_encoder=binary,workers=4)
            first=resume.pack(*args,**opts,stop_after_chunks=2)
            assert first["paused"]
            shutil.copytree(work,clone)
            def call(*args,ok=True):
                p=subprocess.run([str(binary),"checkpoint-advance",str(src),str(stage),str(index),str(work),*map(str,args)],capture_output=True)
                assert (p.returncode==0)==ok,p.stderr[:300]
                return json.loads(p.stdout) if ok else None
            initial=json.loads((work/"state.json").read_text())
            for key in ("prefix","rows"):
                with (work/(key+".bin")).open("ab") as f:f.write(b"tail")
            a=call("--workers",2,"--stop-after-chunks",2)
            assert a["recovered_chunks"]==2 and a["new_chunks"]==2 and a["tail_bytes"]==8
            assert a["initial_hash_bytes"]==initial["prefix"][0]+initial["rows"][0]
            state=json.loads((work/"state.json").read_text())
            assert a["append_hash_bytes"]==state["prefix"][0]+state["rows"][0]-a["initial_hash_bytes"]
            assert state["chunk"]==4
            # Refuse committed corruption before mutating either stream.
            path=work/"rows.bin";data=path.read_bytes();assert data
            path.write_bytes(bytes([data[0]^1])+data[1:]);call(ok=False);path.write_bytes(data)
            b=call("--workers",4)
            assert b["complete"] and b["actual_notes"]==1600 and b["new_chunks"]==report["chunks"]-4
            # Completed workspace must not invoke the native compressor again.
            c=call();assert c["new_chunks"]==0 and c["append_hash_bytes"]==0
            with patch.object(resume,"native_chunk",side_effect=AssertionError("unexpected recompression")):
                final=resume.pack(*args,**opts)
            assert final["new_chunks"]==0 and final["record_sha256"]==built["record_sha256"]
            resume.pack(src,stage,index,reference,clone,*args[5:],**opts)
            assert dest.read_bytes()==reference.read_bytes()
            assert validate_paged.validate(dest,1600)["record_sha256"]==built["record_sha256"]
            print(json.dumps({"notes":1600,"adaptive":adaptive,"initial_hash_bytes":a["initial_hash_bytes"],
                              "append_hash_bytes":a["append_hash_bytes"],"native_incremental":True,"verified":True}),flush=True)
            dest.unlink();reference.unlink();shutil.rmtree(work);shutil.rmtree(clone)
if __name__=="__main__":run(Path(sys.argv[1]).resolve())
