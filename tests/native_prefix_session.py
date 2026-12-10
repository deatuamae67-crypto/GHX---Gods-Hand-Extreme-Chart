"""Persistent binary protocol, transport identity, rollback after child failure."""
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
    with tempfile.TemporaryDirectory(prefix="ghx-pipe-") as tmp:
        root=Path(tmp);src=root/"src";stage=root/"stage";index=root/"index"
        src.write_text('{"song":{"notes":[{"sectionNotes":['+
                       ','.join('[%d,%d,0,"%s"]'%(i*7,i%4,"x"*160) for i in range(2500))+']}]}}')
        built=ghx_stage.build(src,stage,2500);ghx_stage_index.build(src,stage,index,65536,2500)
        dest=root/"out";work=root/"work";reference=root/"reference";other=root/"other"
        args=(src,stage,index,dest,work,"fast",8192,4,True,True,1,64,2500)
        opts=dict(adaptive=True,persist_pages=True,native_encoder=binary)
        actual_start=resume.NativeSession.start;starts=[]
        def start(self):
            was=self.proc is None;actual_start(self)
            if was:starts.append(self.proc.pid)
        with patch.object(resume.NativeSession,"start",start):
            first=resume.pack(*args,**opts,workers=4,stop_after_chunks=2)
            assert first["paused"] and len(starts)==1
            state=(work/"state.json").read_bytes()
            # Simulate a child death immediately after starting the next request.
            def killed(self,raw,expected,append):
                self.start();self.proc.kill();self.proc.wait()
                raise ValueError("simulated child interruption")
            with patch.object(resume.NativeSession,"encode",killed):
                try:resume.pack(*args,**opts,workers=2)
                except ValueError:pass
                else:raise AssertionError("child failure not propagated")
            assert (work/"state.json").read_bytes()==state and not dest.exists()
            final=resume.pack(*args,**opts,workers=1)
            assert final["recovered_chunks"]==2 and final["record_sha256"]==built["record_sha256"]
            assert len(starts)==3
        resume.pack(src,stage,index,reference,other,*args[5:],**opts,workers=2,native_transport="files")
        assert dest.read_bytes()==reference.read_bytes()
        dest.unlink()
        with patch.object(resume.NativeSession,"start",side_effect=AssertionError("no new chunks")):
            final=resume.pack(*args,**opts)
        assert final["new_chunks"]==0 and dest.read_bytes()==reference.read_bytes()
        assert validate_paged.validate(dest,2500)["record_sha256"]==built["record_sha256"]
        # Raw protocol rejects oversized, truncated and inconsistent requests.
        note=b"[0,1,0]";record=ghx.RECORD.pack(0,len(note))+note
        for request in (resume.PIPE_REQUEST.pack(b"GXPC",resume.PIPE_LIMIT+1,1),
                        resume.PIPE_REQUEST.pack(b"GXPC",len(record),1)+record[:-1],
                        resume.PIPE_REQUEST.pack(b"GXPC",len(record),2)+record,
                        b"BAD!"):
            p=subprocess.run([str(binary),"serve-prefix-chunks","--profile","fast"],input=request,capture_output=True)
            assert p.returncode!=0 and p.stdout.startswith(resume.PIPE_MAGIC)
        print(json.dumps({"notes":2500,"transport_identity":True,"failure_rollback":True,"verified":True}),flush=True)
if __name__=="__main__":run(Path(sys.argv[1]).resolve())
