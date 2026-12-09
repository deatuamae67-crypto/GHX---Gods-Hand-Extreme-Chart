"""Seed bank and container fuzzers; test explicit resource-rejection boundaries."""
import argparse
import bz2
import hashlib
import json
import lzma
import os
from pathlib import Path
import random
import struct
import subprocess
import tempfile
import zlib
import ghx
import ghx_paged as paged
import ghx_hierarchy as hierarchy
import ghx_trained as trained
import validate_ghx
import validate_paged
from security_fuzz import archive_cases, raw_fixture, outcome, run, reseal

def bank_cases(root):
    rng=random.Random(4344);raw=raw_fixture();banks=[]
    banks.append([[16]*256 for _ in range(5)])
    banks.append([trained.normalize([rng.randrange(1000) for _ in range(256)]) for _ in range(5)])
    banks.append([trained.normalize([int(i==j)*100000 for i in range(256)]) for j in range(5)])
    banks.append([trained.normalize([i+1 for i in range(256)]) for _ in range(5)])
    count=0
    for i,bank in enumerate(banks):
        payload=trained.encode(raw,bank)
        assert trained.decode(payload,len(raw),bank,ghx.decompress)==raw
        assert validate_paged.trained(payload,len(raw),bank)==raw
        def emit(name,models):
            encoded=struct.pack("<I1280H",len(raw),*(x for row in models for x in row))+payload
            (root/name).write_bytes(encoded)
        emit(f"valid-{i}",bank)
        for name,value in (("zero",0),("overflow",65535),("sum",bank[0][0]+1)):
            bad=[row[:] for row in bank];bad[0][0]=value
            assert not outcome(lambda:trained.decode(payload,len(raw),bad,ghx.decompress))[0]
            assert not outcome(lambda:validate_paged.trained(payload,len(raw),bad))[0]
            emit(f"{name}-{i}",bad);count+=1
        count+=1
    print(json.dumps({"bank_seeds":count,"valid_banks":len(banks)}),flush=True)

def archive_seeds(root,corpus):
    count=0
    for path,rev in archive_cases(root):
        data=path.read_bytes()
        for mode in (0,3):
            (corpus/f"{path.stem}-{mode}").write_bytes(bytes([mode])+data);count+=1
        # Valid checksum around deliberately invalid count.
        (corpus/f"{path.stem}-overflow").write_bytes(b"\0"+reseal(data,rev,"notes",1<<64));count+=1
        if rev>=3:
            side=root/(path.stem+".ghxi");embedded=root/(path.stem+"-embedded.ghx")
            hierarchy.build(path,side,120);hierarchy.embed(path,embedded,120)
            (corpus/f"{path.stem}-sidecar").write_bytes(b"\2"+struct.pack("<I",len(data))+data+side.read_bytes())
            (corpus/f"{path.stem}-embedded").write_bytes(b"\1"+embedded.read_bytes());count+=2
    print(json.dumps({"container_seeds":count,"revisions":list(range(1,9))}),flush=True)

def resources(root,binary):
    checks=0
    # Decoders must reject oversize expansion with a tiny declared output.
    raw=b"x"*(2<<20)
    for codec,packed in ((1,zlib.compress(raw)),(2,bz2.compress(raw)),(3,lzma.compress(raw))):
        for decode in (ghx.decompress,validate_ghx.decode):
            assert not outcome(lambda:decode(codec,packed,64))[0];checks+=1
    from native_conformance import archive
    bad=root/"resource.ghx";small=b"[0,0,0]";record=ghx.RECORD.pack(0,len(small))+small
    for codec,packed in ((1,zlib.compress(raw)),(2,bz2.compress(raw)),(3,lzma.compress(raw))):
        bad.write_bytes(archive([(codec,record,packed,1)]))
        run(binary,"validate",bad,ok=False);checks+=1
    # Oversized root budget is a resource-policy refusal, not wire corruption.
    src=root/"large-root.json";src.write_text(json.dumps({"song":{"notes":[{"sectionNotes":[[1,0,0]]}],"metadata":"x"*16384}}))
    path=root/"large-root.ghx";ghx.pack(src,path,"fast",compressed_manifest=True)
    env=os.environ.copy();env["GHX_MAX_MANIFEST_BYTES"]="4096"
    for script,args in (("validate_ghx.py",[str(path)]),("ghx.py",["verify",str(path)])):
        p=subprocess.run([os.sys.executable,script,*args],env=env,capture_output=True,timeout=30)
        assert p.returncode!=0;checks+=1
    p=subprocess.run([str(binary),"validate",str(path)],env=env,capture_output=True,timeout=30)
    assert p.returncode==1 and b"Sanitizer" not in p.stderr;checks+=1
    assert validate_ghx.validate(path)["actual_notes"]==1
    # Bounded recursion and malformed JSON root, with a matching hash.
    data=path.read_bytes();tag,start,length,_=ghx.FOOTER.unpack(data[-52:])
    for meta in (b"["*1024+b"]"*1024,b'{"chart":{},"notes":1,"notes":2,"blocks":[8]}'):
        bad.write_bytes(data[:start]+meta+ghx.FOOTER.pack(b"GHXE",start,len(meta),ghx.digest(meta)))
        assert not outcome(lambda:validate_ghx.validate(bad))[0]
        run(binary,"validate",bad,ok=False);checks+=1
    print(json.dumps({"resource_rejection_checks":checks,"verified":True}),flush=True)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--native",type=Path,required=True)
    p.add_argument("--bank-corpus",type=Path,required=True);p.add_argument("--archive-corpus",type=Path,required=True)
    a=p.parse_args()
    for path in (a.bank_corpus,a.archive_corpus):path.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="ghx-extended-") as tmp:
        root=Path(tmp);bank_cases(a.bank_corpus);archive_seeds(root,a.archive_corpus);resources(root,a.native.resolve())
if __name__=="__main__":main()
