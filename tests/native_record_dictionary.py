"""Cross-language production codec 35: explicit IDs and full archive parity."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import ghx
import ghx_record_dictionary as d
import record_dictionary_research as research
import validate_ghx
import validate_paged
from native_conformance import archive

def run(binary,encoder):
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);raw_path=root/"raw";payload_path=root/"payload";out=root/"chart.ghx"
        def call(exe,*args,ok=True):
            result=subprocess.run([str(exe),*map(str,args)],capture_output=True,timeout=300)
            assert (result.returncode==0)==ok,(args,result.stderr[:500])
            return result.stdout
        for rows in (
            [(0,b'[0,1,0,"Normal"]')]*20000,
            [(i//7,("[%d,%d,0]"%(i%5,i%3)).encode()) for i in range(777)],
            [(0,br'[1e-2,1,-0.00,"\u0041\/"]'),(2,b"[0,1,0]"),(2,b"[0,1,0]")],
            [(0,b"[0,1,0]")],
        ):
            raw=b"".join(ghx.RECORD.pack(s,len(n))+n for s,n in rows);raw_path.write_bytes(raw)
            for payload,info in research.candidates(raw):
                payload_path.write_bytes(payload);call(encoder,"--decode",35,payload_path,raw_path)
                assert ghx.decompress(35,payload,len(raw))==validate_ghx.decode(35,payload,len(raw))==raw
            call(encoder,"--encode",35,raw_path,payload_path)
            payload=payload_path.read_bytes()
            assert ghx.decompress(35,payload,len(raw))==validate_ghx.decode(35,payload,len(raw))==raw
            out.write_bytes(archive([(35,raw,payload,len(rows))],section_count=max(s for s,_ in rows)+1))
            assert call(binary,"records",out,"--max-notes",len(rows))==raw
            assert validate_ghx.validate(out,len(rows))["record_sha256"]==hashlib.sha256(raw).hexdigest()
            for bad in (payload[:-1],payload+b"\0",bytes([2])+payload[1:]):
                payload_path.write_bytes(bad);call(encoder,"--decode",35,payload_path,raw_path,ok=False)
        src=root/"src.json";n=20000;note=b'[0,1,0,"Normal"]'
        src.write_bytes(b'{"song":{"notes":[{"sectionNotes":['+b",".join([note]*n)+b']}]}}')
        native=root/"native.ghx";python=root/"python.ghx"
        call(binary,"pack",src,native,"--profile","absolute","--compact-blocks","--page-rows",16,"--block-size",8388608,"--max-notes",n)
        import ghx_paged as paged
        paged.pack(src,python,"absolute",8388608,16,False,n,False,True)
        expected=hashlib.sha256((ghx.RECORD.pack(0,len(note))+note)*n).hexdigest()
        for path in (native,python):
            report=validate_paged.validate(path,n)
            assert report["actual_notes"]==n and report["record_sha256"]==expected
            with paged.PagedReader(path) as r:
                assert r.block_payload(0)[0]==35
        # Resume journal must accept the production ID in the physical block.
        dest=root/"resume.ghx";journal=root/"journal"
        call(binary,"pack",src,dest,"--profile","absolute","--compact-blocks","--page-rows",16,
             "--block-size",8388608,"--max-notes",n,"--checkpoint",journal,"--stop-after-blocks",1)
        call(binary,"pack",src,dest,"--profile","absolute","--compact-blocks","--page-rows",16,
             "--block-size",8388608,"--max-notes",n,"--checkpoint",journal)
        assert validate_paged.validate(dest,n)["record_sha256"]==expected
        print(json.dumps({"codec":35,"notes":n,"native_bytes":native.stat().st_size,"python_bytes":python.stat().st_size,"verified":True}),flush=True)
if __name__=="__main__":run(Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve())
