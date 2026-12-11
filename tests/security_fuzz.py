"""Deterministic seed generation and differential mutation tests.

Only synthetic fixtures. A successful decode is not necessarily an error:
mutated compressed bytes may legally decode to different raw records.
Archive hashes must reject accidental mutation; independently resealed
metadata exercises parsers beyond the checksum layer.
"""
import argparse
import hashlib
import json
import lzma
from pathlib import Path
import random
import struct
import subprocess
import tempfile
import zlib
import ghx
import ghx_paged as paged
import ghx_grouped as grouped
import ghx_hierarchy as hierarchy
import ghx_trained as trained
import train_models
import validate_ghx
import validate_paged

IDS=tuple(range(28))+(30,35,40)
BANK=[[16]*256 for _ in range(5)]
REJECT=(ValueError,EOFError,OSError,zlib.error,lzma.LZMAError,UnicodeError,struct.error,OverflowError)
SEED=0x47485843

def raw_fixture():
    out=bytearray()
    for i in range(96):
        note=b'[%d,%d,%d,"Normal",{"tag":"a,b"}]'%(i*i,i%4,i%9)
        if i in (0,1):note=b'[0,3,0,"same"]'
        if i==2:note=b'[-0.000,2,1E-20]'
        out+=ghx.RECORD.pack(0,len(note))+note
    return bytes(out)

def run(binary,*args,ok=None,timeout=60):
    p=subprocess.run([str(binary),*map(str,args)],capture_output=True,timeout=timeout)
    if p.returncode not in (0,1):
        raise AssertionError(("unexpected native exit",args,p.returncode,p.stderr[-4000:]))
    if b"Sanitizer" in p.stderr or b"runtime error:" in p.stderr:
        raise AssertionError(("sanitizer finding",args,p.stderr[-4000:]))
    if ok is not None and (p.returncode==0)!=ok:
        raise AssertionError((args,p.returncode,p.stderr[-4000:]))
    return p

def decode(codec,payload,size,independent=False):
    if codec==27:
        return validate_paged.trained(payload,size,BANK) if independent else trained.decode(payload,size,BANK,ghx.decompress)
    return (validate_ghx.decode if independent else ghx.decompress)(codec,payload,size)

def outcome(fn):
    try:return True,fn()
    except REJECT:return False,None

def seeds(encoder,root,corpus):
    corpus.mkdir(parents=True,exist_ok=True)
    raw=raw_fixture();source=root/"raw";source.write_bytes(raw);cases=[]
    for codec in IDS:
        if codec==40:
            note0=b'[0,1,0]';note1=b'[1,1,0]'
            raw=b''.join(ghx.RECORD.pack(0,len(n))+n for n in [note0,note1]+[note0]*1000)
        source.write_bytes(raw)
        if codec==27:payload=trained.encode(raw,BANK)
        else:
            target=root/"payload"
            run(encoder,"--encode",codec,source,target,ok=True)
            payload=target.read_bytes()
        assert decode(codec,payload,len(raw))==raw
        assert decode(codec,payload,len(raw),True)==raw
        (corpus/f"codec-{codec:02d}").write_bytes(struct.pack("<BI",codec,len(raw))+payload)
        cases.append((codec,payload,len(raw)))
    return cases

def mutate(data,rng):
    if not data:return b"\0"
    mode=rng.randrange(6);pos=rng.randrange(len(data))
    if mode==0:return data[:pos]+bytes([data[pos]^(1<<rng.randrange(8))])+data[pos+1:]
    if mode==1:return data[:pos]
    if mode==2:return data[:pos]+data[pos+1:]
    if mode==3:return data[:pos]+rng.randbytes(rng.randrange(1,9))+data[pos:]
    if mode==4:return data[:pos]+b"\xff"*min(8,len(data)-pos)+data[pos+8:]
    return data+rng.randbytes(rng.randrange(1,9))

def codec_fuzz(cases,rounds,encoder,root,corpus):
    rng=random.Random(SEED);tested=0;differences=[];batch=[];reference=[]
    for codec,payload,size in cases:
        variants=[(payload,0),(payload,8*1024**2+1),(b"",size),(payload[:-1],size),(payload+b"\0",size)]
        variants += [(mutate(payload,rng),size) for _ in range(rounds)]
        variants += [(rng.randbytes(rng.randrange(1,128)),rng.randrange(1,512)) for _ in range(rounds)]
        for data,n in variants:
            a=outcome(lambda:decode(codec,data,n));b=outcome(lambda:decode(codec,data,n,True))
            if a[0] and len(a[1])!=n or b[0] and len(b[1])!=n:
                raise AssertionError(("wrong output extent",codec,n))
            batch.append((codec,data,n));reference.append((a,b))
            if a!=b:
                differences.append({"codec":codec,"size":n,"payload_sha256":hashlib.sha256(data).hexdigest(),
                                    "reference_accepts":a[0],"independent_accepts":b[0]})
            tested+=1
    request=root/"batch.bin";response=root/"batch-results.bin"
    with request.open("wb") as out:
        out.write(struct.pack("<I",len(batch)))
        for codec,data,n in batch:out.write(struct.pack("<BII",codec,n,len(data))+data)
    run(encoder,"--decode-batch",request,response,ok=True,timeout=180)
    native_mismatches=[]
    with response.open("rb") as f:
        for i,((codec,data,n),(a,b)) in enumerate(zip(batch,reference)):
            status,length=struct.unpack("<BI",ghx.exact_read(f,5))
            assert status in (0,1) and (length==n if status else length==0)
            native=(bool(status),ghx.exact_read(f,length) if status else None)
            if native!=a or native!=b:
                digest=hashlib.sha256(data).hexdigest()
                native_mismatches.append({"case":i,"codec":codec,"size":n,"payload_sha256":digest,
                    "reference_accepts":a[0],"independent_accepts":b[0],"native_accepts":native[0]})
                (corpus/f"mismatch-{i:06d}").write_bytes(struct.pack("<BI",codec,n)+data)
        assert not f.read(1)
    print(json.dumps({"codec_cases":tested,"codecs":list(IDS),"differential_mismatches":differences,
                      "native_mismatches":native_mismatches}),flush=True)
    if differences or native_mismatches:raise AssertionError("decoder differential mismatch; inspect reproducer artifacts")

def archive_cases(root):
    source=root/"source.json"
    chart={"song":{"notes":[{"sectionNotes":[[i*4,i%4,i%9,"x"] for i in range(120)]},{"sectionNotes":[]}]}}
    source.write_text(ghx.encode_json(chart),encoding="utf-8")
    for rev in (1,2):
        path=root/f"rev-{rev}.ghx";ghx.pack(source,path,"fast",128,indexed=rev==2)
        yield path,rev
    for rev in (3,4,6):
        path=root/f"rev-{rev}.ghx";paged.pack(source,path,"fast",128,1,True,120,False,rev>=4,1 if rev==6 else None)
        yield path,rev
        if rev in (4,6):
            target=root/f"rev-{rev+1}.ghx";train_models.train(path,target,120,True)
            yield target,rev+1
            g=root/f"rev-8-base-{rev+1}.ghx";grouped.reframe(target,g,(16,),120,True)
            yield g,8

def reseal(data,rev,key,value):
    tag,start,length,digest=ghx.FOOTER.unpack(data[-52:])
    stored=data[start:start+length]
    if rev>=3:
        mode,n=struct.unpack_from("<BQ",stored)
        root=ghx.decode_json(paged.expand(stored[9:],n,bool(mode)))
    elif tag==b"GHXZ":root=ghx.decode_json(ghx.expand_manifest(stored))
    else:root=ghx.decode_json(stored)
    root[key]=value
    raw=ghx.encode_json(root).encode()
    if rev>=3:stored=paged.envelope(raw)
    else:stored=raw;tag=b"GHXE"
    return data[:start]+stored+ghx.FOOTER.pack(tag,start,len(stored),ghx.digest(stored))

def archive_fuzz(root,binary,rounds,corpus):
    corpus.mkdir(parents=True,exist_ok=True)
    rng=random.Random(SEED+1);tested=0
    for path,rev in archive_cases(root):
        data=path.read_bytes();validator=validate_paged.validate if rev>=3 else validate_ghx.validate
        (corpus/(path.stem+'-ordinary')).write_bytes(b'\0'+data)
        (corpus/(path.stem+'-reseal')).write_bytes(b'\3'+data)
        cls=paged.PagedReader if rev>=3 else ghx.Reader
        assert validator(path,120)["actual_notes"]==120
        run(binary,"validate",path,ok=True)
        bad=root/"bad.ghx"
        def reference():
            with cls(bad) as r:return sum(1 for _ in r.records(120))
        # Deliberately malformed root values with valid outer SHA-256.
        invalid=[reseal(data,rev,"notes",1<<64),reseal(data,rev,"notes",True),
                 reseal(data,rev,"blocks",False),reseal(data,rev,"chart",[])]
        if rev>=3:
            invalid += [reseal(data,rev,"directory",1<<64),reseal(data,rev,"page_rows",0),
                        reseal(data,rev,"directory_sha256","0"*64)]
        if rev==8:
            invalid += [reseal(data,rev,"base_revision",8),reseal(data,rev,"directory_groups",17)]
        for changed in invalid:
            bad.write_bytes(changed)
            assert not outcome(reference)[0]
            assert not outcome(lambda:validator(bad,120))[0]
            run(binary,"validate",bad,ok=False);tested+=1
        for changed in [data[:-1],data+b"\0"]+[mutate(data,rng) for _ in range(rounds)]:
            bad.write_bytes(changed)
            a=outcome(reference);b=outcome(lambda:validator(bad,120))
            c=run(binary,"validate",bad)
            if a[0]!=b[0] or a[0]!=(c.returncode==0):
                raise AssertionError(("archive acceptance mismatch",rev,hashlib.sha256(changed).hexdigest(),a[0],b[0],c.returncode))
            if a[0]:assert a[1]==b[1]["actual_notes"]==json.loads(c.stdout)["actual_notes"]==120
            tested+=1
        if rev==8:
            side=root/"index.ghxi";embedded=root/"embedded.ghx"
            if side.exists():side.unlink()
            if embedded.exists():embedded.unlink()
            hierarchy.build(path,side,120);hierarchy.embed(path,embedded,120)
            (corpus/(path.stem+'-sidecar')).write_bytes(b'\2'+struct.pack('<I',len(data))+data+side.read_bytes())
            (corpus/(path.stem+'-embedded')).write_bytes(b'\1'+embedded.read_bytes())
            run(binary,"verify-hierarchy",path,side,ok=True);run(binary,"verify-embedded",embedded,ok=True)
            broken=root/"broken.ghxi";idx=side.read_bytes()
            # Flip authenticated root bytes and truncate fixed footer.
            root_offset=hierarchy.FOOTER.unpack(idx[-hierarchy.FOOTER.size:])[-3]
            for changed in (idx[:-1],idx[:root_offset]+bytes([idx[root_offset]^1])+idx[root_offset+1:]):
                broken.write_bytes(changed)
                assert not outcome(lambda:hierarchy.verify(path,broken,120))[0]
                run(binary,"verify-hierarchy",path,broken,ok=False);tested+=1
            bad.write_bytes(embedded.read_bytes()[:-1])
            assert not outcome(lambda:hierarchy.verify(bad,max_notes=120))[0]
            run(binary,"verify-embedded",bad,ok=False);tested+=1
    print(json.dumps({"archive_cases":tested,"revisions":list(range(1,9)),"verified":True}),flush=True)

def bank_fuzz(corpus):
    corpus.mkdir(parents=True,exist_ok=True)
    raw=raw_fixture();rng=random.Random(SEED+2);tested=0
    for i in range(12):
        counts=[[rng.randrange(10000) for _ in range(256)] for _ in range(5)]
        if i==0:counts=[[0]*256 for _ in range(5)]
        if i==1:counts=[[10**20]+[0]*255 for _ in range(5)]
        bank=[trained.normalize(f) for f in counts];payload=trained.encode(raw,bank)
        assert trained.decode(payload,len(raw),bank,ghx.decompress)==raw
        assert validate_paged.trained(payload,len(raw),bank)==raw
        def emit(name,models):
            wire=struct.pack("<I",len(raw))+b"".join(struct.pack("<256H",*f) for f in models)+payload
            (corpus/name).write_bytes(wire)
        emit(f"valid-{i}",bank)
        for k,value in enumerate((0,4097,65535)):
            bad=[f.copy() for f in bank];bad[i%5][i%256]=value
            emit(f"invalid-{i}-{k}",bad)
            assert not outcome(lambda:trained.decode(payload,len(raw),bad,ghx.decompress))[0]
            assert not outcome(lambda:validate_paged.trained(payload,len(raw),bad))[0]
            tested+=1
        bad=[f.copy() for f in bank];bad[4][255]+=1
        emit(f"bad-sum-{i}",bad)
        assert not outcome(lambda:trained.decode(payload,len(raw),bad,ghx.decompress))[0]
        assert not outcome(lambda:validate_paged.trained(payload,len(raw),bad))[0]
        tested+=1
    print(json.dumps({"valid_banks":12,"invalid_banks":tested}),flush=True)

def resource_tests():
    import bz2
    raw=b"x"*(1<<20)
    for codec,packed in ((1,zlib.compress(raw)),(2,bz2.compress(raw)),(3,lzma.compress(raw))):
        for size in (1,1024,8*1024**2+1):
            assert not outcome(lambda:decode(codec,packed,size))[0]
            assert not outcome(lambda:decode(codec,packed,size,True))[0]
    print(json.dumps({"resource_boundary_cases":9,"verified":True}),flush=True)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--native",type=Path,required=True)
    p.add_argument("--encoder",type=Path,required=True);p.add_argument("--corpus",type=Path,required=True)
    p.add_argument("--rounds",type=int,default=16);a=p.parse_args()
    if not 1<=a.rounds<=256:p.error("bounded deterministic rounds")
    with tempfile.TemporaryDirectory(prefix="ghx-security-") as tmp:
        root=Path(tmp);cases=seeds(a.encoder.resolve(),root,a.corpus.resolve())
        bank_fuzz(a.corpus.resolve().parent/'fuzz-bank-corpus')
        codec_fuzz(cases,a.rounds,a.encoder.resolve(),root,a.corpus.resolve());archive_fuzz(root,a.native.resolve(),a.rounds,a.corpus.resolve().parent/'fuzz-archive-corpus')
        resource_tests()
if __name__=="__main__":main()
