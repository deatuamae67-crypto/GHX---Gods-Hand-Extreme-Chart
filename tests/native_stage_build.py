"""Native source->GXST/GXSI->checkpoint->GHX, lexical byte and Python parity."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import ghx
import ghx_stage
import ghx_stage_index as si
import validate_paged

def run(binary):
    with tempfile.TemporaryDirectory(prefix="ghx-native-build-stage-") as tmp:
        root=Path(tmp);src=root/"src";stage=root/"stage";index=root/"index"
        py_stage=root/"py-stage";py_index=root/"py-index";work=root/"work";dest=root/"out"
        def call(command,*args,ok=True):
            p=subprocess.run([str(binary),command,*map(str,args)],capture_output=True)
            assert (p.returncode==0)==ok,(command,p.stderr[:500])
            return p
        note='[-0.000,1,1E-20,"'+("x"*300)+'"]'
        src.write_text('{"extra":true,"song":{"notes":[{"sectionNotes":[]},{"sectionNotes":['+
                       ','.join([note]*1100)+']},{"missing":true}]}}',encoding="utf-8")
        expected=ghx_stage.build(src,py_stage,1100);si.build(src,py_stage,py_index,65536,1100)
        built=json.loads(call("stage-build",src,stage,index,"--target-bytes",65536,"--max-notes",1100).stdout)
        assert built["record_sha256"]==expected["record_sha256"]
        assert stage.read_bytes()==py_stage.read_bytes() and index.read_bytes()==py_index.read_bytes()
        with si.Index(stage,index) as reader:assert reader.verify(src,1100)["actual_notes"]==1100
        call("checkpoint-init",src,stage,index,work,"--profile","fast","--section-rows",1,"--group-width",64,"--max-notes",1100)
        call("checkpoint-advance",src,stage,index,work,"--workers",4,"--stop-after-chunks",2)
        call("checkpoint-advance",src,stage,index,work,"--workers",2)
        call("checkpoint-finalize",src,stage,index,work,dest)
        assert validate_paged.validate(dest,1100)["record_sha256"]==built["record_sha256"]
        call("stage-build",src,stage,index,ok=False)
        # Native lexical JSON preserves noncanonical escapes and decimal spellings.
        for p in (src,stage,index):p.unlink()
        literal=br'[1e-2,1,-0.00,"\u0041\/"]'
        src.write_bytes(b'{"song":{"notes":[{"sectionNotes":['+literal+b']}]}}')
        built=json.loads(call("stage-build",src,stage,index,"--max-notes",1).stdout)
        raw=call("stage-index-records",src,stage,index,0,1).stdout
        assert raw==ghx.RECORD.pack(0,len(literal))+literal and hashlib.sha256(raw).hexdigest()==built["record_sha256"]
        for p in (stage,index):p.unlink()
        call("stage-build",src,stage,index,"--max-notes",0,ok=False);assert not stage.exists() and not index.exists()
        src.write_text('{"song":{"notes":[{"sectionNotes":[[1,2,0]],"bad":INVALID}]}}')
        call("stage-build",src,stage,index,ok=False);assert not stage.exists() and not index.exists()
        src.write_text('{"song":{"notes":[]}}')
        report=json.loads(call("stage-build",src,stage,index,"--max-notes",0).stdout)
        assert report["actual_notes"]==0 and report["chunks"]==0
        print(json.dumps({"notes":1100,"stage_index_byte_identity":True,"native_pipeline":True,"verified":True}),flush=True)
if __name__=="__main__":run(Path(sys.argv[1]).resolve())
