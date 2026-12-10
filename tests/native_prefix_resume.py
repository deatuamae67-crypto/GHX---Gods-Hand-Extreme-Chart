"""Hybrid native compression and persistent Python metadata/checkpoint orchestration."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch
import ghx
import ghx_prefix_resume as resume
import ghx_stage
import ghx_stage_index
import validate_paged

def run(binary):
    with tempfile.TemporaryDirectory(prefix="ghx-native-prefix-") as tmp:
        root=Path(tmp);src=root/"chart.json";stage=root/"stage";index=root/"index"
        sections=[]
        for i in range(7):
            notes=['[-0.000,1,1E-20,"'+("x"*300)+'"]']*(0 if i%3==0 else 250)
            sections.append('{"sectionNotes":['+','.join(notes)+'],"padding":"'+("y"*12000)+'"}')
        src.write_text('{"song":{"notes":['+','.join(sections)+']}}',encoding="utf-8")
        built=ghx_stage.build(src,stage,1000);ghx_stage_index.build(src,stage,index,65536,1000)
        for compact,section,group,adaptive in ((False,None,0,False),(True,3,64,True)):
            dest=root/"out";work=root/"work";plain=root/"plain";other=root/"other"
            args=(src,stage,index,dest,work,"fast",8192,5,True,compact,section,group,1000)
            opts=dict(adaptive=adaptive,persist_pages=True,native_encoder=binary)
            with patch.object(ghx,"compress",side_effect=AssertionError("Python note compression used")):
                first=resume.pack(*args,**opts,workers=4,stop_after_chunks=2)
                assert first["paused"] and not dest.exists()
                for path in (work/"prefix.bin",work/"block_pages.bin"):
                    with path.open("ab") as f:f.write(b"uncommitted")
                final=resume.pack(*args,**opts,workers=1)
                assert final["recovered_chunks"]==2
                assert validate_paged.validate(dest,1000)["record_sha256"]==built["record_sha256"]
                resume.pack(src,stage,index,plain,other,*args[5:],**opts,workers=2)
                assert dest.read_bytes()==plain.read_bytes()
                native=dest.read_bytes();dest.unlink()
                with patch.object(resume,"native_chunk",side_effect=AssertionError("completed chunk reencoded")):
                    final=resume.pack(*args,**opts,workers=4)
                assert final["new_chunks"]==0 and dest.read_bytes()==native
            dest.unlink();plain.unlink()
            import shutil
            shutil.rmtree(work);shutil.rmtree(other)
            print(json.dumps({"notes":1000,"adaptive":adaptive,"group_width":group,"verified":True}),flush=True)
        raw=root/"raw";frames=root/"frames";rows=root/"rows"
        raw.write_bytes(b"\0"*7)
        p=subprocess.run([str(binary),"encode-prefix-chunk",str(raw),str(frames),str(rows)],capture_output=True)
        assert p.returncode!=0
if __name__=="__main__":run(Path(sys.argv[1]).resolve())
