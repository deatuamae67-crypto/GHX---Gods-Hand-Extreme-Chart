"""Matched revision 4/5/6/7 candidate cost including model bank and section pages."""
import argparse
import hashlib
import json
from pathlib import Path
import random
import tempfile
from time import perf_counter
import ghx
import ghx_paged as paged
import train_models
import validate_paged

def fixture(path,n,sections):
    rng=random.Random(921);records=hashlib.sha256();metadata=hashlib.sha256()
    with path.open("wb") as out:
        out.write(b'{"song":{"notes":[')
        for i in range(sections):
            skeleton={"index":i,"marker":f"section-{i:08d}","sectionNotes":[]}
            data=ghx.encode_json(skeleton).encode()
            metadata.update(len(data).to_bytes(8,"little"));metadata.update(data)
            if i:out.write(b",")
            out.write(data[:-2]) # retain the opening bracket of sectionNotes
            # Emit one explicit note for each source ordinal in the section.
            for j in range(i*n//sections,(i+1)*n//sections):
                note=[j*4+rng.randrange(4),rng.randrange(4),rng.randrange(16),"type-"+str(rng.randrange(8))]
                raw=ghx.encode_json(note).encode()
                if j!=i*n//sections:out.write(b",")
                out.write(raw);records.update(ghx.RECORD.pack(i,len(raw)));records.update(raw)
            out.write(b"]}")
        out.write(b"]}}")
    return records.hexdigest(),metadata.hexdigest()

def verify(path,n,sections,record_digest,metadata_digest):
    report=validate_paged.validate(path,n)
    assert report["actual_notes"]==n and report["record_sha256"]==record_digest
    with paged.PagedReader(path) as r:
        assert len(r.sections)==sections
        h=hashlib.sha256()
        for s in r.sections:
            data=ghx.encode_json(s).encode();h.update(len(data).to_bytes(8,"little"));h.update(data)
        assert h.hexdigest()==metadata_digest
        return r.revision

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--notes",type=int,default=20000)
    p.add_argument("--sections",type=int,default=1000)
    p.add_argument("--profile",choices=ghx.PROFILES,default="fast")
    a=p.parse_args()
    if not 1<=a.notes<=100000 or not 1<=a.sections<=100000:p.error("bounded benchmark")
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);source=root/"chart.json";digest,meta=fixture(source,a.notes,a.sections)
        for rows in (0,128):
            old=root/f"base-{rows}.ghx";new=root/f"train-{rows}.ghx"
            start=perf_counter()
            paged.pack(source,old,a.profile,65536,256,True,a.notes,False,True,rows or None)
            elapsed=perf_counter()-start
            rev=verify(old,a.notes,a.sections,digest,meta)
            print(json.dumps({"revision":rev,"bytes":old.stat().st_size,"notes":a.notes,"sections":a.sections,
                "profile":a.profile,"seconds":elapsed,"operation":"pack","verified":True}),flush=True)
            start=perf_counter()
            report=train_models.train(old,new,a.notes,force=True);elapsed=perf_counter()-start
            rev=verify(new,a.notes,a.sections,digest,meta)
            print(json.dumps(dict(report,revision=rev,notes=a.notes,sections=a.sections,profile=a.profile,
                seconds=elapsed,operation="forced-training",verified=True)),flush=True)

if __name__=="__main__":main()
