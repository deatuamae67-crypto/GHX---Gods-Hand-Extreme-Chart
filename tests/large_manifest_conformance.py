"""Real >64 MiB metadata regression; bounded, explicit, no note expansion."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import ghx
import validate_ghx


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--native",type=Path,required=True)
    a=p.parse_args()
    native=str(a.native.resolve())
    limit=str(96<<20)
    # A single large metadata string plus two explicit duplicate notes.
    # No large note count or procedural note representation is involved.
    size=65<<20
    base_env=dict(os.environ)
    env=dict(base_env,GHX_MAX_MANIFEST_BYTES=limit)
    default_env=dict(base_env,GHX_MAX_MANIFEST_BYTES=str(64<<20))
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);src=root/"source.json"
        with src.open("wb") as f:
            f.write(b'{"song":{"notes":[{"sectionNotes":[[1,0,0],[1,0,0]],"label":"')
            for _ in range(65):f.write(b"a"*(1<<20))
            f.write(b'"}]}}')
        def run(*cmd,environment=env,ok=True):
            r=subprocess.run([str(x) for x in cmd],env=environment,
                             capture_output=True,timeout=240)
            if (r.returncode==0)!=ok:
                raise RuntimeError(f"unexpected result {cmd}: {r.stderr[-1000:]!r}")
            return r.stdout
        expected=b"\x00\x00\x00\x00\x07\x00\x00\x00[1,0,0]"*2
        for implementation in ("python","native"):
            for compact in (False,True):
                dst=root/f"{implementation}-{compact}.ghx"
                command=[sys.executable,"ghx.py"] if implementation=="python" else [native]
                flags=["--profile","fast","--indexed"]
                if compact:flags.append("--compressed-manifest")
                run(*command,"pack",src,dst,*flags)
                run(sys.executable,"validate_ghx.py",dst,environment=default_env,ok=False)
                run(native,"validate",dst,environment=default_env,ok=False)
                report=json.loads(run(sys.executable,"validate_ghx.py",dst))
                assert report["actual_notes"]==2
                assert json.loads(run(native,"validate",dst))["actual_notes"]==2
                run(native,"validate",dst,environment=dict(env,GHX_MAX_MANIFEST_NODES="1"),ok=False)
                assert json.loads(run(native,"validate",dst,environment=dict(env,GHX_MAX_MANIFEST_NODES="100")))["actual_notes"]==2
                assert run(native,"records",dst)==expected
                run(sys.executable,"ghx.py","verify",dst,"--against",src)
                os.environ["GHX_MAX_MANIFEST_BYTES"]=limit
                with ghx.Reader(dst) as reader:
                    assert len(reader.chart["song"]["notes"][0]["label"])==size
                    assert reader.compressed_manifest==compact
                    print(json.dumps({"implementation":implementation,"compressed":compact,
                                      "metadata_text_bytes":size,"archive_bytes":dst.stat().st_size,
                                      "actual_notes":2,"record_sha256":hashlib.sha256(expected).hexdigest(),
                                      "default_budget_rejected":True,"verified":True}),flush=True)
                dst.unlink()
    print("large manifest regression passed",flush=True)


if __name__=="__main__":
    main()
