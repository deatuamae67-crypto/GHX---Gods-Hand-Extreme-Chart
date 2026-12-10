"""Source-bound, explicit-record staging stream for repeated/resumed GHX packing.

Local trusted cache, not a GHX archive or an authenticated signature.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import struct
import tempfile
import ghx
import ghx_sections
import train_models

MAGIC=b"GXST\x01\0\0\0"
HEADER=struct.Struct("<8s32s")
EVENT=struct.Struct("<BIQ") # kind, section ordinal, byte length
FOOTER=struct.Struct("<4sQQQQ32s32s")
NOTE=0
SECTION=1

def require(ok,msg):
    if not ok:raise ValueError(msg)

class Stage:
    def __init__(self,path,source_digest,max_notes=ghx.DEFAULT_LIMIT,*,defer_event_verification=False):
        require(type(max_notes) is int and 0<=max_notes<2**64,"invalid stage note budget")
        require(isinstance(source_digest,bytes) and len(source_digest)==32,"invalid source fingerprint")
        require(type(defer_event_verification) is bool,"invalid stage verification policy")
        self.f=open(path,"rb")
        try:
            f=self.f;length=f.seek(0,2)
            require(length>=HEADER.size+FOOTER.size+1,"truncated stage")
            f.seek(0);self.header=ghx.exact_read(f,HEADER.size);magic,binding=HEADER.unpack(self.header)
            require(magic==MAGIC and binding==source_digest,"stage/source mismatch")
            f.seek(length-FOOTER.size)
            self.footer=ghx.exact_read(f,FOOTER.size)
            tag,self.end,n,self.notes,self.sections,self.event_hash,root_hash=FOOTER.unpack(self.footer)
            require(tag==b"GXSE" and HEADER.size<=self.end and 0<n<=ghx.manifest_budget()
                    and self.end+n+FOOTER.size==length and self.notes<=max_notes
                    and self.sections<=2**32,"invalid stage footer")
            f.seek(self.end);root=ghx.exact_read(f,n);self.root_bytes=root
            require(ghx.digest(root)==root_hash,"stage root hash mismatch")
            self.chart=ghx.decode_json(root)
            require(not ghx.sections_of(self.chart),"stage root must omit section skeletons")
            # Verify all event bytes before a resumed compressor can modify its journal.
            # Deferred mode is only for a transactional final replay: its
            # callbacks must be discarded on any failure. Ordinary readers
            # still authenticate the entire event region before callbacks.
            if not defer_event_verification:
                f.seek(HEADER.size);h=hashlib.sha256();left=self.end-HEADER.size
                while left:
                    chunk=ghx.exact_read(f,min(left,1<<20));h.update(chunk);left-=len(chunk)
                require(h.digest()==self.event_hash,"stage event hash mismatch")
            self.max_notes=max_notes
        except BaseException:self.f.close();raise
    def __enter__(self):return self
    def __exit__(self,*args):self.f.close()
    def replay(self,emit_raw,emit_section=None,*,check_notes=False,expected_stage_sha256=None):
        f=self.f;f.seek(HEADER.size);h=hashlib.sha256()
        full=hashlib.sha256(self.header) if expected_stage_sha256 is not None else None
        seen=section=0;has_notes=False;skeletons=[]
        while f.tell()<self.end:
            require(self.end-f.tell()>=EVENT.size,"truncated stage event")
            head=ghx.exact_read(f,EVENT.size);kind,ordinal,n=EVENT.unpack(head)
            require(kind in (NOTE,SECTION) and ordinal==section and
                    0<n<=(ghx.MAX_NOTE if kind==NOTE else ghx.manifest_budget()) and n<=self.end-f.tell(),
                    "invalid stage event extent or ordinal")
            payload=ghx.exact_read(f,n);h.update(head);h.update(payload)
            if full is not None:full.update(head);full.update(payload)
            if kind==NOTE:
                require(seen<self.notes and seen<self.max_notes,"stage note count exceeded")
                if check_notes:
                    note=ghx.decode_json(payload);ghx.validate_note(note)
                    require(ghx.encode_json(note).encode()==payload,"noncanonical stage note")
                emit_raw(ordinal,payload);seen+=1;has_notes=True
            else:
                value=ghx.decode_json(payload);ghx_sections.check_section(value)
                require(not has_notes or "sectionNotes" in value,"stage notes without sectionNotes")
                require(ghx.encode_json(value).encode()==payload,"noncanonical stage skeleton")
                if emit_section is None:skeletons.append(value)
                else:emit_section(ordinal,value)
                section+=1;has_notes=False
                require(section<=self.sections,"stage section count exceeded")
        require(seen==self.notes and section==self.sections and not has_notes and h.digest()==self.event_hash,
                "stage event digest/count mismatch")
        if full is not None:
            full.update(self.root_bytes);full.update(self.footer)
            require(full.digest()==expected_stage_sha256,"stage fingerprint mismatch during replay")
        # Return fresh root data; replay may be called repeatedly.
        chart=ghx.decode_json(ghx.encode_json(self.chart).encode())
        chart["song"]["notes"]=skeletons
        return chart

def build(source,destination,max_notes=ghx.DEFAULT_LIMIT):
    source=Path(source);dest=Path(destination);ghx.distinct(source,dest)
    require(not dest.exists() and not dest.is_symlink(),"stage destination exists")
    require(type(max_notes) is int and 0<=max_notes<2**64,"invalid note budget")
    binding=train_models.fingerprint(source)
    with tempfile.TemporaryDirectory(prefix=".ghx-stage-",dir=dest.parent) as tmp:
        candidate=Path(tmp)/"stage";events=hashlib.sha256();records=hashlib.sha256()
        notes=sections=0
        with source.open(encoding="utf-8") as src,candidate.open("wb") as out:
            out.write(HEADER.pack(MAGIC,binding))
            def event(kind,section,payload):
                require(0<=section<2**32 and 0<len(payload)<=(ghx.MAX_NOTE if kind==NOTE else ghx.manifest_budget()),"stage event exceeds limits")
                head=EVENT.pack(kind,section,len(payload))
                out.write(head);out.write(payload);events.update(head);events.update(payload)
            def emit(section,note):
                nonlocal notes
                require(notes<max_notes and section==sections,"invalid source note count or section")
                payload=ghx.encode_json(note).encode();event(NOTE,section,payload)
                records.update(ghx.RECORD.pack(section,len(payload)));records.update(payload);notes+=1
            def emit_section(section,value):
                nonlocal sections
                require(section==sections,"source section order mismatch")
                ghx_sections.check_section(value);event(SECTION,section,ghx.encode_json(value).encode());sections+=1
            chart=ghx.parse_chart(src,emit,emit_section)
            root=ghx.encode_json(chart).encode();require(0<len(root)<=ghx.manifest_budget(),"stage root exceeds budget")
            end=out.tell();out.write(root)
            out.write(FOOTER.pack(b"GXSE",end,len(root),notes,sections,events.digest(),ghx.digest(root)))
            out.flush();os.fsync(out.fileno())
        actual=hashlib.sha256()
        with Stage(candidate,binding,max_notes) as stage:
            def digest_record(section,payload):
                actual.update(ghx.RECORD.pack(section,len(payload)));actual.update(payload)
            recovered=stage.replay(digest_record,lambda *_:None,check_notes=True)
            require(ghx.encode_json(recovered)==ghx.encode_json(chart) and actual.digest()==records.digest(),
                    "stage roundtrip mismatch")
        require(train_models.fingerprint(source)==binding,"source changed during staging")
        os.link(candidate,dest)
    return {"actual_notes":notes,"sections":sections,"record_sha256":records.hexdigest(),
            "source_sha256":binding.hex(),"bytes":dest.stat().st_size,"valid":True}

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("source");parser.add_argument("destination")
    parser.add_argument("--max-notes",type=int,default=ghx.DEFAULT_LIMIT);a=parser.parse_args()
    try:print(json.dumps(build(a.source,a.destination,a.max_notes)));return 0
    except (ValueError,OSError,EOFError) as e:parser.exit(1,"GHX stage: "+str(e)+"\n")
if __name__=="__main__":raise SystemExit(main())
