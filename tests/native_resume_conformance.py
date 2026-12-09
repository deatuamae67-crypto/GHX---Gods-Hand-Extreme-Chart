"""Native resume and pause conformance, including partial/corrupt journal."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import validate_ghx
import validate_paged
import redundancy_benchmark as fixture

def run(binary):
    def call(*args,ok=True):
        result=subprocess.run([str(binary),"pack",*map(str,args)],capture_output=True)
        if (result.returncode==0)!=ok:raise ValueError(f"unexpected native resume status: {result.stderr[:300]!r}")
        return json.loads(result.stdout) if ok else None
    with tempfile.TemporaryDirectory(prefix="ghx-native-resume-") as tmp:
        root=Path(tmp);src=root/"chart.json";expected=fixture.fixture(src,400,"periodic")
        for rev,layout in ((1,[]),(2,["--indexed"]),(3,["--page-rows","4","--indexed"]),(4,["--page-rows","4","--compact-blocks","--indexed"]),(6,["--section-rows","1","--page-rows","4","--indexed"])):
            dest=root/"out.ghx";journal=root/"state";plain=root/"plain.ghx"
            settings=["--profile","fast","--block-size","240","--max-notes","400",*layout]
            args=[src,dest,*settings,"--checkpoint",journal]
            first=call(*args,"--stop-after-blocks",3)
            assert first["paused"] and not first["valid"] and first["new_blocks"]==3 and not dest.exists()
            saved=journal.read_bytes()
            second=call(*args,"--stop-after-blocks",2)
            assert second["reused_blocks"]==3 and second["new_blocks"]==2
            result=call(*args);assert result["valid"] and result["reused_blocks"]==5
            call(src,plain,*settings);reference=plain.read_bytes()
            assert dest.read_bytes()==reference
            v=validate_ghx if rev<3 else validate_paged
            assert v.validate(dest,400)["record_sha256"]==expected
            dest.unlink()
            result=call(*args);assert result["new_blocks"]==0 and dest.read_bytes()==reference
            dest.unlink()
            journal.write_bytes(saved[:-1]);result=call(*args)
            assert result["reused_blocks"]==2 and result["repaired_tail"] and dest.read_bytes()==reference
            dest.unlink()
            journal.write_bytes(saved[:-1]+bytes([saved[-1]^1]));call(*args,ok=False)
            assert not dest.exists()
            journal.write_bytes(saved);call(*args,"--workers",2,ok=False)
            lock=root/"state.lock";lock.mkdir();call(*args,ok=False);assert lock.is_dir();lock.rmdir()
            original=src.read_bytes();src.write_bytes(original+b"\n");call(*args,ok=False);src.write_bytes(original)
            assert not dest.exists()
            journal.unlink();plain.unlink()
            print(json.dumps({"revision":rev,"notes":400,"record_sha256":expected,"verified":True}),flush=True)
if __name__=="__main__":run(Path(sys.argv[1]).resolve())
