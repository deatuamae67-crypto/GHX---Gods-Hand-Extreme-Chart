"""Cross-language GXST replay, native checkpoint v3 and corruption checks."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import ghx_stage
import ghx_resume
import validate_paged

def run(binary):
    def call(*args,ok=True):
        result=subprocess.run([str(binary),"pack",*map(str,args)],capture_output=True)
        if (result.returncode==0)!=ok:raise ValueError(f"unexpected native stage status: {result.stderr[:300]!r}")
        return json.loads(result.stdout) if ok else None
    with tempfile.TemporaryDirectory(prefix="ghx-native-stage-") as tmp:
        root=Path(tmp);src=root/"chart.json";stage=root/"chart.stage"
        src.write_text('{"extra":"before","song":{"notes":[{"sectionNotes":['+
            ','.join(['[-0.000,1,1E-20,{"x":"a,b"}]']*300)+
            '],"lengthInSteps":16},{"sectionNotes":[]},{"extra":true},{"sectionNotes":['+
            ','.join(['[12,3,0,"same"]']*300)+']}],"name":"after"}}',encoding="utf-8")
        built=ghx_stage.build(src,stage,600);original=stage.read_bytes()
        for adaptive in (False,True):
            for section in (False,True):
                dest=root/"out";journal=root/"journal";reference=root/"reference";other=root/"other"
                settings=["--profile","fast","--block-size","2048","--page-rows","4","--compact-blocks","--indexed","--max-notes","600"]
                if adaptive:settings.append("--adaptive-blocks")
                if section:settings+=["--section-rows","1"]
                args=[src,dest,*settings,"--checkpoint",journal,"--stage",stage]
                first=call(*args,"--workers",4,"--stop-after-blocks",2)
                assert first["paused"] and not dest.exists() and journal.read_bytes()[:8]==b"GXNJ\x03\0\0\0"
                final=call(*args,"--workers",1)
                assert final["valid"] and final["reused_blocks"]==2
                report=validate_paged.validate(dest,600)
                assert report["record_sha256"]==built["record_sha256"] and report["actual_notes"]==600
                call(src,reference,*settings,"--checkpoint",other,"--stage",stage,"--workers",2)
                assert reference.read_bytes()==dest.read_bytes()
                native=dest.read_bytes();dest.unlink()
                replay=call(*args,"--workers",2);assert replay["new_blocks"]==0 and dest.read_bytes()==native
                dest.unlink()
                call(src,dest,*settings,"--checkpoint",journal,ok=False)
                damaged=bytearray(original);damaged[ghx_stage.HEADER.size+ghx_stage.EVENT.size]^=1
                stage.write_bytes(damaged);call(*args,ok=False);assert not dest.exists()
                stage.write_bytes(original)
                # Cross-language semantic and exact canonical record digest.
                py=root/"python";pyjournal=root/"pyjournal"
                ghx_resume.pack(src,py,pyjournal,"fast",2048,4,True,True,1 if section else None,0,600,adaptive=adaptive,stage=stage)
                assert validate_paged.validate(py,600)["record_sha256"]==report["record_sha256"]
                for p in (journal,reference,other,py,pyjournal):p.unlink()
                print(json.dumps({"adaptive":adaptive,"section_paged":section,"notes":600,"record_sha256":report["record_sha256"],"verified":True}),flush=True)
if __name__=="__main__":run(Path(sys.argv[1]).resolve())
