"""Persistent ordinal index for immutable, previously verified GXST v1.

This is an auxiliary file, not a GHX codec or a restartable parser state.
"""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import ghx
import ghx_sections
import ghx_stage as st
import train_models

MAGIC=b"GXSI\x01\0\0\0"
HEADER=struct.Struct("<8sQ40s100s32sQ")
# Byte interval, half-open note ordinals, section ordinals, pending-note flags, event SHA-256.
ENTRY=struct.Struct("<QQQQQQBB32s")
FOOTER=struct.Struct("<4sQ32s")
TARGETS=(65536,1048576,8388608)
# A bounded snapshot authenticates the exact bytes that callbacks consume.
# Larger metadata events retain the existing streaming two-pass fallback.
SNAPSHOT_LIMIT=8<<20
require=st.require

def read(f,n):return ghx.exact_read(f,n)

def binding(f):
    size=f.seek(0,2)
    require(size>=st.HEADER.size+st.FOOTER.size+1,"truncated stage")
    f.seek(0);head=read(f,st.HEADER.size)
    f.seek(size-st.FOOTER.size);tail=read(f,st.FOOTER.size)
    magic,_=st.HEADER.unpack(head)
    tag,end,n,notes,sections,events_hash,root_hash=st.FOOTER.unpack(tail)
    require(magic==st.MAGIC and tag==b"GXSE" and st.HEADER.size<=end and
            0<n<=ghx.manifest_budget() and end+n+st.FOOTER.size==size and sections<=2**32,"invalid stage binding")
    f.seek(end);root=read(f,n)
    require(ghx.digest(root)==root_hash and not ghx.sections_of(ghx.decode_json(root)),"invalid stage root")
    return size,head,tail,end,notes,sections,events_hash

def event(f,end,section,has_notes):
    require(end-f.tell()>=st.EVENT.size,"truncated indexed event")
    head=read(f,st.EVENT.size);kind,ordinal,n=st.EVENT.unpack(head)
    require(kind in (st.NOTE,st.SECTION) and ordinal==section and
            0<n<=(ghx.MAX_NOTE if kind==st.NOTE else ghx.manifest_budget()) and n<=end-f.tell(),
            "invalid indexed event")
    data=read(f,n)
    value=ghx.decode_json(data)
    if kind==st.NOTE:ghx.validate_note(value)
    else:
        ghx_sections.check_section(value)
        require(not has_notes or "sectionNotes" in value,"notes without section skeleton")
    require(ghx.encode_json(value).encode()==data,"noncanonical indexed event")
    return head,kind,data

def entries(f,b,target):
    _,_,_,end,notes,sections,expected=b
    f.seek(st.HEADER.size);seen=section=0;has_notes=False
    h=hashlib.sha256();chunk=hashlib.sha256()
    start=f.tell();first=0;first_section=0;initial=False
    while f.tell()<end:
        head,kind,data=event(f,end,section,has_notes)
        h.update(head);h.update(data);chunk.update(head);chunk.update(data)
        if kind==st.NOTE:
            require(seen<notes,"stage note count exceeded")
            seen+=1;has_notes=True
        else:
            require(section<sections,"stage section count exceeded")
            section+=1;has_notes=False
        if f.tell()-start>=target or f.tell()==end:
            stop=f.tell()
            yield (start,stop,first,seen,first_section,section,int(initial),int(has_notes),chunk.digest())
            start=stop;first=seen;first_section=section;initial=has_notes;chunk=hashlib.sha256()
    require(seen==notes and section==sections and not has_notes and h.digest()==expected,"stage event count or hash mismatch")

class Index:
    def __init__(self,stage_path,index_path):
        self.stage=open(stage_path,"rb")
        try:
            self.f=open(index_path,"rb")
            try:
                self.binding=binding(self.stage)
                length=self.f.seek(0,2)
                require(length>=HEADER.size+FOOTER.size,"truncated stage index")
                self.f.seek(0);header=read(self.f,HEADER.size)
                magic,size,head,tail,self.stage_hash,self.target=HEADER.unpack(header)
                require(magic==MAGIC and (size,head,tail)==self.binding[:3] and self.target in TARGETS,
                        "stage index binding mismatch")
                self.f.seek(length-FOOTER.size)
                tag,self.count,expected=FOOTER.unpack(read(self.f,FOOTER.size))
                require(tag==b"GXIE" and self.count*ENTRY.size==length-HEADER.size-FOOTER.size,
                        "invalid index extent")
                self.f.seek(HEADER.size);h=hashlib.sha256(header)
                end,notes,sections=self.binding[3:6]
                pos=st.HEADER.size;seen=section=0;pending=0
                for _ in range(self.count):
                    data=read(self.f,ENTRY.size);h.update(data)
                    a,z,n0,n1,s0,s1,p0,p1,_=ENTRY.unpack(data)
                    require(a==pos and a<z<=end and n0==seen and n0<=n1<=notes and
                            s0==section and s0<=s1<=sections and p0==pending and p1 in (0,1) and
                            n1-n0+s1-s0>0,"invalid index chain")
                    # All but the last chunk end at the first event at or
                    # after target bytes; full verification checks exact cuts.
                    if z!=end:require(z-a>=self.target,"short nonterminal index chunk")
                    pos=z;seen=n1;section=s1;pending=p1
                require(pos==end and seen==notes and section==sections and not pending and h.digest()==expected,
                        "index count or hash mismatch")
            except BaseException:self.f.close();raise
        except BaseException:self.stage.close();raise
    def __enter__(self):return self
    def __exit__(self,*args):self.f.close();self.stage.close()
    def entry(self,i):
        require(type(i) is int and 0<=i<self.count,"invalid index ordinal")
        self.f.seek(HEADER.size+i*ENTRY.size);return ENTRY.unpack(read(self.f,ENTRY.size))
    def verify(self,source,max_notes=ghx.DEFAULT_LIMIT):
        require(type(max_notes) is int and 0<=self.binding[4]<=max_notes<2**64,"note budget exceeded")
        initial=train_models.fingerprint(source)
        require(st.HEADER.unpack(self.binding[1])[1]==initial,"stage source mismatch")
        # entries() below already verifies every event and the entire event
        # hash. The root and extents were verified by binding() at open.
        require(train_models.fingerprint(self.stage.name)==self.stage_hash,"full stage hash mismatch")
        count=0
        for row in entries(self.stage,self.binding,self.target):
            require(count<self.count and row==self.entry(count),"stage index entry differs from verified scan")
            count+=1
        require(count==self.count,"stage index entry count mismatch")
        require(train_models.fingerprint(source)==initial and train_models.fingerprint(self.stage.name)==self.stage_hash,
                "source or stage changed during index verification")
        return {"actual_notes":self.binding[4],"sections":self.binding[5],"chunks":count,"valid":True}
    def locate(self,ordinal):
        require(type(ordinal) is int and 0<=ordinal<self.binding[4],"note ordinal outside stage")
        # First chunk whose exclusive note end exceeds the ordinal.
        # This skips any number of empty-section-only chunks.
        lo,hi=0,self.count
        while lo<hi:
            mid=(lo+hi)//2
            if self.entry(mid)[3]<=ordinal:lo=mid+1
            else:hi=mid
        require(lo<self.count,"missing indexed note")
        row=self.entry(lo);require(row[2]<=ordinal<row[3],"index note gap")
        return lo
    def authenticated_chunk(self,a,z,digest):
        """Return stream, logical end and physical stage bytes read."""
        f=self.stage;f.seek(a)
        if z-a<=SNAPSHOT_LIMIT:
            snapshot=read(f,z-a)
            require(ghx.digest(snapshot)==digest,"indexed chunk hash mismatch")
            return io.BytesIO(snapshot),z-a,z-a
        h=hashlib.sha256();left=z-a
        while left:
            data=read(f,min(left,1<<20));h.update(data);left-=len(data)
        require(h.digest()==digest,"indexed chunk hash mismatch")
        f.seek(a);return f,z,2*(z-a)

    def visit_chunk(self,i,note_visitor,section_visitor):
        """Visit every event in one verified chunk, including empty sections."""
        a,z,n0,n1,s0,s1,p0,p1,digest=self.entry(i)
        f,end,bytes_read=self.authenticated_chunk(a,z,digest)
        h=hashlib.sha256();seen=n0;section=s0;pending=bool(p0)
        while f.tell()<end:
            head,kind,data=event(f,end,section,pending)
            h.update(head);h.update(data)
            if kind==st.NOTE:
                require(seen<n1,"indexed chunk note count exceeded")
                note_visitor(section,data);seen+=1;pending=True
            else:
                require(section<s1,"indexed chunk section count exceeded")
                section_visitor(section,data);section+=1;pending=False
        require(seen==n1 and section==s1 and pending==bool(p1) and h.digest()==digest,
                "indexed chunk coverage or digest mismatch")
        return {"actual_notes":n1-n0,"sections":s1-s0,"event_bytes_read":bytes_read}

    def records(self,begin,end,visitor,*,max_notes=ghx.DEFAULT_LIMIT):
        """Read an interval from an immutable, previously fully verified pair.

        The caller must have verified the pair (or explicitly accepted that
        trusted-index precondition). Each selected chunk is hashed before use.
        """
        require(type(begin) is int and type(end) is int and 0<=begin<=end<=self.binding[4] and
                type(max_notes) is int and 0<=end-begin<=max_notes<2**64,"invalid ordinal range or budget")
        if begin==end:return {"actual_notes":0,"chunks_read":0,"event_bytes_read":0}
        i=self.locate(begin);emitted=chunks=bytes_read=0;f=self.stage
        while i<self.count:
            a,z,n0,n1,s0,s1,p0,p1,digest=self.entry(i)
            if n0>=end:break
            # Authenticate exactly the selected bytes before callbacks.
            f,chunk_end,charged=self.authenticated_chunk(a,z,digest)
            h=hashlib.sha256();seen=n0;section=s0;pending=bool(p0)
            while f.tell()<chunk_end:
                head,kind,data=event(f,chunk_end,section,pending)
                h.update(head);h.update(data)
                if kind==st.NOTE:
                    require(seen<n1,"indexed chunk note count exceeded")
                    if begin<=seen<end:
                        visitor(section,data);emitted+=1
                    seen+=1;pending=True
                else:
                    require(section<s1,"indexed chunk section count exceeded")
                    section+=1;pending=False
            require(seen==n1 and section==s1 and pending==bool(p1) and h.digest()==digest,
                    "indexed chunk coverage or digest mismatch")
            chunks+=1;bytes_read+=charged;i+=1
            if n1>=end:break
        require(emitted==end-begin,"indexed range count mismatch")
        return {"actual_notes":emitted,"chunks_read":chunks,"event_bytes_read":bytes_read}

def build(source,stage_path,destination,target=1048576,max_notes=ghx.DEFAULT_LIMIT):
    source,stage_path,dest=map(Path,(source,stage_path,destination))
    require(target in TARGETS,"invalid index chunk target")
    require(not dest.exists() and not dest.is_symlink(),"index destination exists")
    ghx.distinct(source,dest);ghx.distinct(stage_path,dest)
    initial=train_models.fingerprint(source);stage_hash=train_models.fingerprint(stage_path)
    with st.Stage(stage_path,initial,max_notes):pass
    with tempfile.TemporaryDirectory(prefix=".ghx-stage-index-",dir=dest.parent) as tmp:
        candidate=Path(tmp)/"index"
        with stage_path.open("rb") as f,candidate.open("wb") as out:
            b=binding(f);header=HEADER.pack(MAGIC,*b[:3],stage_hash,target)
            out.write(header);h=hashlib.sha256(header);count=0
            for row in entries(f,b,target):
                data=ENTRY.pack(*row);out.write(data);h.update(data);count+=1
            out.write(FOOTER.pack(b"GXIE",count,h.digest()));out.flush();os.fsync(out.fileno())
        with Index(stage_path,candidate) as idx:report=idx.verify(source,max_notes)
        require(train_models.fingerprint(source)==initial and train_models.fingerprint(stage_path)==stage_hash,
                "source or stage changed during indexing")
        os.link(candidate,dest)
    return dict(report,index_bytes=dest.stat().st_size,target_bytes=target)

def main():
    parser=argparse.ArgumentParser(description=__doc__);sub=parser.add_subparsers(dest="command",required=True)
    for name in ("build","verify","records"):
        p=sub.add_parser(name);p.add_argument("source");p.add_argument("stage");p.add_argument("index")
        p.add_argument("--max-notes",type=int,default=ghx.DEFAULT_LIMIT)
        if name=="build":p.add_argument("--target-bytes",type=int,choices=TARGETS,default=1048576)
        if name=="records":
            p.add_argument("begin",type=int);p.add_argument("end",type=int)
            p.add_argument("--trusted-index",action="store_true",help="skip full source/stage verification; immutable previously verified pair only")
    a=parser.parse_args()
    try:
        if a.command=="build":print(json.dumps(build(a.source,a.stage,a.index,a.target_bytes,a.max_notes)))
        else:
            with Index(a.stage,a.index) as idx:
                if a.command=="verify":print(json.dumps(idx.verify(a.source,a.max_notes)))
                else:
                    if not a.trusted_index:idx.verify(a.source,a.max_notes)
                    def emit(section,data):sys.stdout.buffer.write(ghx.RECORD.pack(section,len(data))+data)
                    report=idx.records(a.begin,a.end,emit,max_notes=a.max_notes)
                    sys.stdout.buffer.flush();print(json.dumps(report),file=sys.stderr)
        return 0
    except (ValueError,OSError,EOFError) as e:parser.exit(1,"GHX stage index: "+str(e)+"\n")
if __name__=="__main__":raise SystemExit(main())
