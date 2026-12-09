"""Force Python and native codec 30 and compare complete actual files."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import ghx
import ghx_predictor as predictor
import validate_ghx
from test_predictor_codec import fixture,forced
from native_conformance import archive

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary",type=Path);parser.add_argument("encoder",type=Path)
    a=parser.parse_args();binary=a.binary.resolve();encoder=a.encoder.resolve()
    def run(exe,*args,ok=True):
        p=subprocess.run([str(exe),*map(str,args)],capture_output=True,timeout=180)
        if (p.returncode==0)!=ok:raise AssertionError((args,p.returncode,p.stderr.decode(errors="replace")))
        return p.stdout
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);r=root/"raw";p=root/"payload";f=root/"chart.ghx"
        raw=fixture();r.write_bytes(raw)
        for mode in predictor.MODES:
            payload=forced(raw,mode);p.write_bytes(payload)
            run(encoder,"--decode",30,p,r)
            f.write_bytes(archive([(30,raw,payload,260)]))
            assert run(binary,"records",f)==raw
            for bad in (payload[:-1],payload+b"\0"):
                p.write_bytes(bad);run(encoder,"--decode",30,p,r,ok=False)
        # A valid fourth-order prediction beyond signed int64.
        raw2=b"".join(ghx.RECORD.pack(0,len(n))+n for n in (
            b"[0,0,0]",b"[0,0,0]",b"[-1000000000000000000,0,0]",
            b"[1000000000000000000,0,0]",b"[1000000000000000000,0,0]"))
        r.write_bytes(raw2);p.write_bytes(forced(raw2,4));run(encoder,"--decode",30,p,r)
        r.write_bytes(raw);run(encoder,"--encode",30,r,p)
        payload=p.read_bytes()
        assert ghx.decompress(30,payload,len(raw))==raw
        assert validate_ghx.decode(30,payload,len(raw))==raw
        f.write_bytes(archive([(30,raw,payload,260)]))
        assert validate_ghx.validate(f)["actual_notes"]==260
        src=root/"chart.json";src.write_text(ghx.encode_json({"song":{"notes":[{"sectionNotes":[[i**3,i%4,i**2,"x"] for i in range(300)]}]}}))
        old=root/"previous.ghx";new=root/"new.ghx"
        run(binary,"pack",src,old,"--profile","v38-absolute")
        run(binary,"pack",src,new,"--profile","absolute")
        assert new.stat().st_size<=old.stat().st_size
        assert run(binary,"records",old)==run(binary,"records",new)
        assert validate_ghx.validate(old)==validate_ghx.validate(new)
        with ghx.Reader(new) as reader:assert reader.block_payload(0)[0]==30
        print(json.dumps({"previous_bytes":old.stat().st_size,"codec30_bytes":new.stat().st_size}),flush=True)
if __name__=="__main__":main()
