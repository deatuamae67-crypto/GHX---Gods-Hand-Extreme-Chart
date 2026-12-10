"""Cross-language native prefix workspace verification and transaction tests."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import ghx_prefix_resume as resume
import ghx_stage
import ghx_stage_index
import validate_paged

def run(binary):
    def call(command,work,ok=True):
        p=subprocess.run([str(binary),command,str(work)],capture_output=True)
        assert (p.returncode==0)==ok,(command,p.stderr[:300])
        return json.loads(p.stdout) if ok else None
    with tempfile.TemporaryDirectory(prefix="ghx-native-workspace-") as tmp:
        root=Path(tmp);src=root/"src";stage=root/"stage";index=root/"index"
        src.write_text('{"song":{"notes":[{"sectionNotes":['+
                       ','.join('[%d,1,0,"%s"]'%(i,"x"*250) for i in range(1600))+
                       ']},{"sectionNotes":[]}]}}',encoding="utf-8")
        built=ghx_stage.build(src,stage,1600);ghx_stage_index.build(src,stage,index,65536,1600)
        for persist in (False,True):
            work=root/"work";clone=root/"clone";dest=root/"out"
            args=(src,stage,index,dest,work,"fast",8192,4,True,True,1,64,1600)
            resume.pack(*args,persist_pages=persist,stop_after_chunks=2)
            state=(work/"state.json").read_bytes()
            info=call("checkpoint-verify",work);assert info["chunks"]==2 and info["files"]==(7 if persist else 2)
            paths=["prefix","rows"]+list(resume.PAGE_FILES if persist else ())
            originals={key:(work/(key+".bin")).read_bytes() for key in paths}
            for key in paths:
                with (work/(key+".bin")).open("ab") as f:f.write(b"tail")
            assert call("checkpoint-verify",work)["tail_bytes"]==4*len(paths)
            # Corrupt committed bytes in the last stream; verification
            # must fail without truncating any other stream.
            key="rows";path=work/(key+".bin");data=path.read_bytes()
            path.write_bytes(bytes([data[0]^1])+data[1:])
            call("checkpoint-recover",work,False)
            for k in paths:
                assert (work/(k+".bin")).stat().st_size==len(originals[k])+4
            path.write_bytes(data)
            path.write_bytes(originals[key]+b"tail")
            assert call("checkpoint-recover",work)["tail_bytes"]==4*len(paths)
            assert all((work/(k+".bin")).read_bytes()==originals[k] for k in paths)
            assert (work/"state.json").read_bytes()==state
            # Produce one more transaction with the established Python writer,
            # then simulate its data writes preceding state publication.
            shutil.copytree(work,clone)
            resume.pack(src,stage,index,dest,clone,*args[5:],persist_pages=persist,stop_after_chunks=1)
            next_state=(clone/"state.json").read_bytes()
            for k in paths:shutil.copyfile(clone/(k+".bin"),work/(k+".bin"))
            (work/"state.next.json").write_bytes(next_state)
            bad=json.loads(next_state);bad["config"]["max_notes"]+=1
            (work/"state.next.json").write_text(json.dumps(bad))
            call("checkpoint-commit",work,False);assert (work/"state.json").read_bytes()==state
            (work/"state.next.json").write_bytes(next_state)
            info=call("checkpoint-commit",work);assert info["chunks"]==3 and not (work/"state.next.json").exists()
            assert (work/"state.json").read_bytes()==next_state
            assert call("checkpoint-verify",work)["tail_bytes"]==0
            lock=work/"lock";lock.mkdir();call("checkpoint-recover",work,False);lock.rmdir()
            result=resume.pack(*args,persist_pages=persist)
            assert result["recovered_chunks"]==3 and result["record_sha256"]==built["record_sha256"]
            assert validate_paged.validate(dest,1600)["record_sha256"]==built["record_sha256"]
            dest.unlink();shutil.rmtree(work);shutil.rmtree(clone)
            print(json.dumps({"schema":2 if persist else 1,"verified":True,"notes":1600}),flush=True)
if __name__=="__main__":run(Path(sys.argv[1]).resolve())
