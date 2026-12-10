"""Whole-window resume with adaptive segmentation and 1/2/4 workers."""
import hashlib
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import ghx
import validate_paged

def run(binary):
    def call(*args,ok=True):
        result=subprocess.run([str(binary),"pack",*map(str,args)],capture_output=True)
        if (result.returncode==0)!=ok:raise ValueError(f"unexpected resume status: {result.stderr[:300]!r}")
        return json.loads(result.stdout) if ok else None
    with tempfile.TemporaryDirectory(prefix="ghx-adaptive-resume-") as tmp:
        root=Path(tmp);src=root/"chart.json";rng=random.Random(855);h=hashlib.sha256()
        n=2000
        with src.open("wb") as out:
            out.write(b'{"song":{"notes":[{"sectionNotes":[')
            for i in range(n):
                note=b'[0,1,0,"Normal"]' if i//180%2==0 else ghx.encode_json([i*7,rng.randrange(4),rng.randrange(500),rng.randbytes(32).hex()]).encode()
                if i:out.write(b",")
                out.write(note);h.update(ghx.RECORD.pack(0,len(note)));h.update(note)
            out.write(b']}]}}')
        expected=h.hexdigest()
        for adaptive in (False,True):
            for section in (False,True):
                journal=root/"state";dest=root/"out.ghx";plain=root/"plain.ghx"
                settings=["--profile","fast","--block-size","8192","--page-rows","4","--compact-blocks","--indexed","--max-notes",str(n)]
                if adaptive:settings.append("--adaptive-blocks")
                if section:settings+=["--section-rows","1"]
                args=[src,dest,*settings,"--checkpoint",journal]
                # Always v2, including fixed mode. Adaptive v2 may switch to 1 worker.
                first=call(*args,"--workers",4,"--stop-after-blocks",3)
                assert first["paused"] and first["new_blocks"]==3 and not dest.exists()
                saved=journal.read_bytes();assert saved[:8]==b"GXNJ\x02\0\0\0"
                second=call(*args,"--workers",2,"--stop-after-blocks",2)
                assert second["paused"] and second["reused_blocks"]==3 and second["new_blocks"]==2
                workers=1 if adaptive else 4
                result=call(*args,"--workers",workers)
                assert result["valid"] and result["reused_blocks"]==5
                call(src,plain,*settings,"--workers",4);reference=plain.read_bytes()
                assert dest.read_bytes()==reference
                assert validate_paged.validate(dest,n)["record_sha256"]==expected
                dest.unlink()
                result=call(*args,"--workers",2)
                assert result["new_blocks"]==0 and dest.read_bytes()==reference
                dest.unlink()
                journal.write_bytes(saved[:-1]);result=call(*args,"--workers",4)
                assert result["reused_blocks"]==2 and result["repaired_tail"] and dest.read_bytes()==reference
                dest.unlink()
                journal.write_bytes(saved[:-1]+bytes([saved[-1]^1]));call(*args,"--workers",4,ok=False)
                assert not dest.exists()
                journal.unlink();plain.unlink()
                print(json.dumps({"adaptive":adaptive,"section_paged":section,"notes":n,"record_sha256":expected,"verified":True}),flush=True)
if __name__=="__main__":run(Path(sys.argv[1]).resolve())
