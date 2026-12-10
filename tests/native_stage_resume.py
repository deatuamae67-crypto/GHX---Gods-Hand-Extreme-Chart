"""Resume staging inside large note arrays and across section boundaries."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import ghx_stage_index as si

def run(binary):
    with tempfile.TemporaryDirectory(prefix="ghx-stage-resume-") as tmp:
        root=Path(tmp);src=root/"src";stage=root/"stage";index=root/"index";work=root/"work"
        other=root/"other";other_index=root/"other-index"
        note=br'[1e-2,1,-0.00,"\u0041\/","'+b"x"*300+b'"]'
        empty=b'{"sectionNotes":[],"padding":"'+b"y"*70000+b'"}'
        src.write_bytes(b'{"meta":true,"song":{"notes":['+empty+b',{"before":123,"sectionNotes":['+
                        b",".join([note]*1100)+b'],"after":-0.00},'+empty+b',{"sectionNotes":['+
                        b",".join([note]*100)+b']}],"name":"after"}}')
        flags=["--target-bytes","65536","--max-notes","1200"]
        def call(*args,ok=True):
            p=subprocess.run([str(binary),"stage-build",str(src),*map(str,args),*flags],capture_output=True)
            assert (p.returncode==0)==ok,p.stderr[:500]
            return json.loads(p.stdout) if ok else None
        reference=call(other,other_index)
        a=call(stage,index,"--checkpoint",work,"--stop-after-chunks",1)
        assert a["paused"] and a["actual_notes"]==0 and a["sections"]==1 and not stage.exists() and not index.exists()
        b=call(stage,index,"--checkpoint",work,"--stop-after-chunks",2)
        assert b["paused"] and b["recovered_chunks"]==1 and b["actual_notes"]>0 and b["sections"]==1
        state=(work/"state.bin").read_bytes();prefix=(work/"events.bin").read_bytes()
        with (work/"events.bin").open("ab") as f:f.write(b"uncommitted")
        # A committed corruption must fail before removing the tail.
        raw=(work/"events.bin").read_bytes();bad=bytearray(raw);bad[41]^=1
        (work/"events.bin").write_bytes(bad)
        call(stage,index,"--checkpoint",work,ok=False)
        assert (work/"events.bin").read_bytes()==bad and (work/"state.bin").read_bytes()==state
        (work/"events.bin").write_bytes(raw)
        original=src.read_bytes();src.write_bytes(original+b"\n")
        call(stage,index,"--checkpoint",work,ok=False);src.write_bytes(original)
        c=call(stage,index,"--checkpoint",work)
        assert c["valid"] and not c["paused"] and c["recovered_chunks"]==3 and c["recovered_notes"]==b["actual_notes"]
        assert c["record_sha256"]==reference["record_sha256"]
        assert stage.read_bytes()==other.read_bytes() and index.read_bytes()==other_index.read_bytes()
        assert (work/"events.bin").read_bytes().startswith(prefix) and b"uncommitted" not in (work/"events.bin").read_bytes()
        with si.Index(stage,index) as ix:
            # Native lexical JSON is intentionally not Python canonical; use native verify below.
            assert ix.binding[4]==1200
        p=subprocess.run([str(binary),"stage-index-verify",str(src),str(stage),str(index)],capture_output=True,check=True)
        assert json.loads(p.stdout)["actual_notes"]==1200
        # A final partial chunk may be rebuilt on retry; output remains exact.
        stage.unlink();index.unlink()
        d=call(stage,index,"--checkpoint",work)
        assert stage.read_bytes()==other.read_bytes() and index.read_bytes()==other_index.read_bytes()
        assert d["record_sha256"]==reference["record_sha256"]
        print(json.dumps({"notes":1200,"resumed_inside_section":True,"byte_identity":True,"verified":True}),flush=True)
if __name__=="__main__":run(Path(sys.argv[1]).resolve())
