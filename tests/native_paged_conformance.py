"""Cross-language revision 3 conformance with forced encodings and tampering."""
from decimal import Decimal
import json
from pathlib import Path
import random
import struct
import subprocess
import sys
import tempfile
from unittest.mock import patch
import zlib

import ghx
import ghx_paged as paged
import validate_paged


def main():
    binary=Path(sys.argv[1]).resolve()
    def run(*args,ok=True):
        result=subprocess.run([str(binary),*map(str,args)],capture_output=True,timeout=60)
        if (result.returncode==0)!=ok:
            raise RuntimeError(f"unexpected result {args}: {result.stderr!r}")
        return result.stdout
    def forced_encoding(binary_page,compressed):
        def encode(raw,indexed):
            if binary_page:raw=paged.compact_page(ghx.decode_json(raw),indexed)
            packed=zlib.compress(raw,9)
            if compressed and len(packed)<len(raw):return packed,len(raw)
            return raw,len(raw)
        return encode

    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);src=root/"source.json"
        rng=random.Random(921)
        notes=[[rng.randrange(-1000,1000),rng.randrange(8),rng.randrange(-50,300),"typed"] for _ in range(500)]
        notes[5]=notes[4]
        src.write_text(json.dumps({"song":{"notes":[{"sectionNotes":notes[:250]},
            {"sectionNotes":[]},{"sectionNotes":notes[250:]}]}}),encoding="utf-8")
        expected=[]
        for i,note in enumerate(notes):
            section=0 if i<250 else 2
            data=ghx.encode_json(note).encode()
            expected.append((note,struct.pack("<II",section,len(data))+data))
        records=b"".join(x[1] for x in expected)
        for indexed in (False,True):
            for binary_page in (False,True):
                for compressed in (False,True):
                    path=root/f"{indexed}-{binary_page}-{compressed}.ghx"
                    with patch.object(paged,"encode_page",forced_encoding(binary_page,compressed)):
                        assert paged.pack(src,path,"fast",1024,3,indexed,500)==500
                    with paged.PagedReader(path) as r:
                        assert r.page_count>1
                        assert r.block_count>3
                        for page in range(r.page_count):
                            pos,first,stored,raw,_=r.entry(page)
                            r.file.seek(pos)
                            data=paged.expand(ghx.exact_read(r.file,stored),raw,stored<raw)
                            assert data.startswith(b"PGD1")==binary_page
                        blocks=r.block_count
                        for i in (0,blocks//2,blocks-1):
                            raw=b"".join(struct.pack("<II",section,len(data))+data
                                  for section,note in r.block_records(i)
                                  for data in [ghx.encode_json(note).encode()])
                            assert run("block",path,i)==raw
                    assert json.loads(run("validate",path))["actual_notes"]==500
                    assert json.loads(run("inspect",path))["revision"]==3
                    assert run("records",path)==records
                    assert validate_paged.validate(path)["actual_notes"]==500
                    for begin,end in ((-200,300),(0,1),(-1000,1000),(20,20),(2000,3000)):
                        for mode in ("range","overlap"):
                            want=b"".join(raw for n,raw in expected if begin<end and n[0]<end and
                                (n[0]>=begin or (mode=="overlap" and n[0]+max(0,n[2])>begin)))
                            assert run(mode,path,begin,end)==want
                            assert run(mode,path,begin,end,"--trusted-index")==want
                    run("validate",path,"--max-notes",499,ok=False)
                    run("range",path,10,0,ok=False)
                    run("block",path,blocks,ok=False)
                    print("native paged",indexed,binary_page,compressed,"OK",flush=True)
        path=root/"corruption.ghx"
        paged.pack(src,path,"fast",1024,3,True,500)
        original=path.read_bytes()
        with paged.PagedReader(path) as r:
            first_page=r.entry(0)[0];directory=r.directory;end=r.end
        for offset in (first_page,directory,end-1,len(original)-1):
            data=bytearray(original);data[offset]^=1;path.write_bytes(data)
            run("validate",path,ok=False)
        path.unlink()
        # Forge an internally hashed page with false bounds.
        paged.pack(src,path,"fast",1024,4096,True,500)
        with paged.PagedReader(path) as r:
            pos,first,stored,raw,_=r.entry(0)
            r.file.seek(pos)
            rows=paged.decode_page(paged.expand(ghx.exact_read(r.file,stored),raw,stored<raw),
                                   first,r.block_count,True)
            rows[0][1]=["0","0","0"]
            meta=dict(r.manifest);prefix=path.read_bytes()[:r.end]
        data=ghx.encode_json(rows).encode()
        stored,n=paged.encode_page(data,True)
        entry=paged.ENTRY.pack(len(prefix),first,len(stored),n,ghx.digest(stored))
        meta["directory"]=len(prefix)+len(stored);meta["directory_sha256"]=ghx.digest(entry).hex()
        payload=paged.envelope(ghx.encode_json(meta).encode())
        offset=meta["directory"]+len(entry)
        path.write_bytes(prefix+stored+entry+payload+ghx.FOOTER.pack(b"GHP3",offset,len(payload),ghx.digest(payload)))
        run("validate",path,ok=False)
        run("range",path,2000,3000,ok=False)
        run("block",path,0,ok=False)
        empty=root/"empty.json";empty.write_text('{"song":{"notes":[]}}')
        archive=root/"empty.ghx";paged.pack(empty,archive,"fast")
        assert json.loads(run("validate",archive))["actual_notes"]==0
        assert run("range",archive,0,1)==b""
        print("native paged corruption, false bounds, budgets and empty archive OK",flush=True)

if __name__=="__main__":main()
