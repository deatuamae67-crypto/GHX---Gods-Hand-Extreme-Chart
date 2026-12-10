"""Read the Python GXSI v1 wire format directly in C++, with exact record parity."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import ghx
import ghx_stage
import ghx_stage_index as si

def run(binary):
    with tempfile.TemporaryDirectory(prefix="ghx-native-index-") as tmp:
        root=Path(tmp);src=root/"src";stage=root/"stage";index=root/"index"
        empty='{"sectionNotes":[],"padding":"'+("x"*70000)+'"}'
        notes='[-0.000,1,1E-20,"'+("y"*300)+'"]'
        src.write_text('{"song":{"notes":['+empty+','+empty+',{"sectionNotes":['+
                       ','.join([notes]*800)+']},'+empty+',{"sectionNotes":['+
                       ','.join(['[12,3,0]']*300)+']}]}}',encoding="utf-8")
        built=ghx_stage.build(src,stage,1100);si.build(src,stage,index,65536,1100)
        def call(command,*args,ok=True):
            p=subprocess.run([str(binary),command,str(src),str(stage),str(index),*map(str,args)],capture_output=True)
            assert (p.returncode==0)==ok,(command,p.stderr[:300])
            return p
        assert json.loads(call("stage-index-verify","--max-notes",1100).stdout)["actual_notes"]==1100
        with si.Index(stage,index) as ix:
            for a,b in ((0,0),(0,1),(190,210),(799,801),(1099,1100),(0,1100),(1100,1100)):
                records=[]
                expected=ix.records(a,b,lambda s,d:records.append(ghx.RECORD.pack(s,len(d))+d))
                p=call("stage-index-records",a,b,"--trusted-index")
                assert p.stdout==b"".join(records)
                result=json.loads(p.stderr)
                assert result["actual_notes"]==b-a and result["event_bytes_read"]==expected["event_bytes_read"]
                if a==0 and b==1100:assert hashlib.sha256(p.stdout).hexdigest()==built["record_sha256"]
            row=ix.entry(ix.locate(0))
        call("stage-index-records",0,1101,"--trusted-index",ok=False)
        call("stage-index-records",0,10,"--trusted-index","--max-notes",9,ok=False)
        source=src.read_bytes();src.write_bytes(source+b"\n")
        call("stage-index-verify",ok=False)
        src.write_bytes(source)
        original=stage.read_bytes();data=bytearray(original);data[row[0]+ghx_stage.EVENT.size]^=1;stage.write_bytes(data)
        assert not call("stage-index-records",0,1,"--trusted-index",ok=False).stdout
        call("stage-index-verify",ok=False)
        stage.write_bytes(original)
        data=bytearray(index.read_bytes());data[si.HEADER.size+20]^=1;index.write_bytes(data)
        call("stage-index-verify",ok=False)
        for p in (src,stage,index):p.unlink()
        src.write_text('{"song":{"notes":[]}}')
        ghx_stage.build(src,stage,0);si.build(src,stage,index,max_notes=0)
        assert json.loads(call("stage-index-verify","--max-notes",0).stdout)["actual_notes"]==0
        assert not call("stage-index-records",0,0,"--trusted-index","--max-notes",0).stdout
        print(json.dumps({"notes":1100,"native_stage_index":True,"verified":True}),flush=True)
if __name__=="__main__":run(Path(sys.argv[1]).resolve())
