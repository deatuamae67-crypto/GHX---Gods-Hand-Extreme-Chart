"""Development production codec 40: archive, reader, writer and resume gates."""
import hashlib
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import ghx
import ghx_paged as paged
import ghx_binary_entropy as codec
import binary_symbol_entropy_research as reference
import validate_binary_entropy as independent
import validate_paged
import validate_ghx
from native_conformance import archive

def run(binary,encoder):
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);raw_path=root/"raw";payload_path=root/"payload";out=root/"forced.ghx"
        def call(exe,*args,ok=True):
            result=subprocess.run([str(exe),*map(str,args)],capture_output=True,timeout=600)
            if (result.returncode==0)!=ok:
                raise ValueError((args,result.returncode,result.stderr[:500]))
            return result.stdout
        rng=random.Random(921)
        for ids in (bytes([0,1]),bytes([0,1])*4096,
                    bytes([0,1]+[int(rng.randrange(100)==0) for _ in range(9998)]),
                    bytes([0,1]+[rng.getrandbits(1) for _ in range(9998)]),
                    bytes([0]*99999+[1])):
            keys=((0,br'[1e-2,1,-0.00,"\u0041\/"]'),(2,b"[0,1,0]"))
            raw=b"".join(ghx.RECORD.pack(keys[i][0],len(keys[i][1]))+keys[i][1] for i in ids)
            raw_path.write_bytes(raw)
            options=reference.candidates(raw)
            assert options
            for payload,_ in options:
                assert ghx.decompress(40,payload,len(raw))==validate_ghx.decode(40,payload,len(raw))==raw
                payload_path.write_bytes(payload);call(encoder,"--decode",40,payload_path,raw_path)
            python_payload=codec.encode(raw)
            assert python_payload is not None
            assert independent.decode(python_payload,len(raw))==raw
            payload_path.write_bytes(python_payload);call(encoder,"--decode",40,payload_path,raw_path)
            call(encoder,"--encode",40,raw_path,payload_path)
            payload=payload_path.read_bytes()
            assert ghx.decompress(40,payload,len(raw))==validate_ghx.decode(40,payload,len(raw))==raw
            out.write_bytes(archive([(40,raw,payload,len(ids))],section_count=3))
            assert call(binary,"records",out,"--max-notes",len(ids))==raw
            assert validate_ghx.validate(out,len(ids))["record_sha256"]==hashlib.sha256(raw).hexdigest()
            for bad in (payload[:-1],payload+b"\0",bytes([255])+payload[1:]):
                payload_path.write_bytes(bad);call(encoder,"--decode",40,payload_path,raw_path,ok=False)
        # Reproduce the actual v0.86 skewed binary fixture. All notes
        # are present in JSON and hashed independently before packing.
        n=20000;rng=random.Random(921);notes=[b"[1,1,0]" if rng.randrange(100)==0 else b"[0,1,0]" for _ in range(n)]
        raw=b"".join(ghx.RECORD.pack(0,len(note))+note for note in notes)
        expected=hashlib.sha256(raw).hexdigest()
        src=root/"src.json";src.write_bytes(b'{"song":{"notes":[{"sectionNotes":['+b",".join(notes)+b']}]}}')
        native=root/"native.ghx";python=root/"python.ghx"
        args=("--profile","absolute","--compact-blocks","--page-rows",16,"--block-size",8388608,"--max-notes",n)
        call(binary,"pack",src,native,*args)
        paged.pack(src,python,"absolute",8388608,16,False,n,False,True)
        tags={}
        for path in (native,python):
            report=validate_paged.validate(path,n)
            assert report["actual_notes"]==n and report["record_sha256"]==expected
            assert call(binary,"records",path,"--max-notes",n)==raw
            with paged.PagedReader(path) as reader:
                tags[path.name]=[reader.block_payload(i)[0] for i in range(reader.block_count)]
        assert 40 in tags[native.name],tags
        dest=root/"resume.ghx";journal=root/"journal"
        call(binary,"pack",src,dest,*args,"--checkpoint",journal,"--stop-after-blocks",1)
        call(binary,"pack",src,dest,*args,"--checkpoint",journal)
        assert validate_paged.validate(dest,n)["record_sha256"]==expected
        print(json.dumps(dict(codec=40,notes=n,native_bytes=native.stat().st_size,
              python_bytes=python.stat().st_size,tags=tags,verified=True)),flush=True)
if __name__=="__main__":run(Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve())
