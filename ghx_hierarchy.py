"""GHXI v1 and GHXH v1: optional persistent temporal index, no note substitution."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import ghx
import ghx_index as ti
import ghx_paged as paged
import validate_paged

HEADER=b"GHXI\x01\0\0\0"
REF=struct.Struct("<QI32s")
FOOTER=struct.Struct("<4sQ52s32sQQQI32s")
TRAILER=struct.Struct("<4sIQQ")
EMPTY=(0,0,bytes(32))
CHUNK=1<<20

def require(ok,msg):
    if not ok:raise ValueError(msg)

def extent(path):
    size=Path(path).stat().st_size
    require(size>=60+8+FOOTER.size+TRAILER.size,"short embedded archive")
    with open(path,"rb") as f:
        f.seek(size-TRAILER.size)
        tag,version,a,i=TRAILER.unpack(ghx.exact_read(f,TRAILER.size))
    require(tag==b"GHXH" and version==1 and a>=60 and i>=8+FOOTER.size and
            a+i+TRAILER.size==size,"invalid embedded trailer")
    return a,i

def binding(path,size=None):
    actual=Path(path).stat().st_size
    if size is None:size=actual
    require(60<=size<=actual,"invalid archive extent")
    with open(path,"rb") as f:
        f.seek(size-52);return size,ghx.exact_read(f,52)

def fingerprint(path,size=None):
    actual=Path(path).stat().st_size
    if size is None:size=actual
    require(type(size) is int and 0<=size<=actual,"invalid fingerprint extent")
    h=hashlib.sha256()
    with open(path,"rb") as f:
        while size:
            data=ghx.exact_read(f,min(size,CHUNK));h.update(data);size-=len(data)
    return h.digest()

def copy_prefix(path,out,size):
    require(type(size) is int and 0<=size<=Path(path).stat().st_size,"invalid copy extent")
    with open(path,"rb") as f:
        while size:
            data=ghx.exact_read(f,min(size,CHUNK));out.write(data);size-=len(data)

def merge(a,b):
    return min(a[0],b[0]),max(a[1],b[1]),max(a[2],b[2])

def page_bounds(reader,page):
    rows=reader.page(page);bounds=rows[0][1]
    for _,other in rows[1:]:bounds=merge(bounds,other)
    return bounds

def candidate(bounds,start,stop,overlap):
    return bounds[0]<stop and bounds[2 if overlap else 1]>=start

class Tree:
    def __init__(self,file,reader,source,offset=0,length=None):
        self.file=file;self.base=offset
        physical=file.seek(0,os.SEEK_END)
        self.size=physical-offset if length is None else length
        require(0<=offset<=physical and 8+FOOTER.size<=self.size<=physical-offset,"invalid hierarchy region")
        require(self.read(0,8)==HEADER,"invalid hierarchy header")
        self.end=self.size-FOOTER.size
        tag,size,footer,self.fingerprint,self.pages,self.width,*root=FOOTER.unpack(self.read(self.end,FOOTER.size))
        self.root=tuple(root)
        require(tag==b"GHIE" and (size,footer)==source,"hierarchy source binding mismatch")
        require(reader.indexed and self.pages==reader.page_count and self.width==reader.page_rows,"hierarchy layout mismatch")
        if self.pages:
            pos,n,_=self.root
            require(8<=pos<=self.end and n==self.end-pos,"invalid hierarchy root extent")
        else:require(self.end==8 and self.root==EMPTY,"invalid empty hierarchy")

    def read(self,pos,n):
        require(0<=pos<=self.size and 0<=n<=self.size-pos,"hierarchy read out of region")
        self.file.seek(self.base+pos);return ghx.exact_read(self.file,n)

    def node(self,ref,internal,ceiling):
        offset,n,h=ref
        require(8<=offset<=ceiling and 0<n<=ghx.MAX_BLOCK and n<=ceiling-offset,"invalid hierarchy node extent")
        raw=self.read(offset,n)
        require(ghx.digest(raw)==h,"hierarchy node hash mismatch")
        p=0;tokens=[]
        for _ in range(3):
            require(len(raw)-p>=4,"truncated bound length")
            k=struct.unpack_from("<I",raw,p)[0];p+=4
            require(0<k<=ti.MAX_TOKEN and k<=len(raw)-p,"invalid hierarchy bound")
            tokens.append(raw[p:p+k].decode("ascii"));p+=k
        bounds=ti.parse_entry(tokens)
        left=right=None
        if internal:
            require(len(raw)-p==2*REF.size,"invalid hierarchy children")
            left=REF.unpack_from(raw,p);right=REF.unpack_from(raw,p+REF.size);p+=2*REF.size
            require(8<=left[0]<right[0]<offset and right[1]==offset-right[0] and
                    left[1]<=right[0]-left[0],"invalid hierarchy child offsets")
        require(p==len(raw),"trailing hierarchy bytes")
        return bounds,left,right

    def verify(self,reader):
        def walk(ref,lo,hi,ceiling):
            bounds,left,right=self.node(ref,hi-lo>1,ceiling)
            if hi-lo==1:
                require(bounds==page_bounds(reader,lo),"invalid hierarchy leaf bounds")
                return ref[0],bounds
            mid=(lo+hi)//2
            a,ab=walk(left,lo,mid,right[0])
            b,bb=walk(right,mid,hi,ref[0])
            require(left[0]+left[1]==b and bounds==merge(ab,bb),"invalid hierarchy subtree")
            return a,bounds
        if self.pages:require(walk(self.root,0,self.pages,self.end)[0]==8,"hierarchy leading gap")

def verify(archive,index=None,max_notes=ghx.DEFAULT_LIMIT):
    a,i=(extent(archive) if index is None else (None,None))
    initial=fingerprint(archive,a)
    result=validate_paged.validate(archive,max_notes,logical_size=a)
    with paged.PagedReader(archive,logical_size=a) as reader,open(archive if index is None else index,"rb") as f:
        tree=Tree(f,reader,binding(archive,a),a or 0,i)
        require(tree.fingerprint==initial,"hierarchy source fingerprint mismatch")
        tree.verify(reader)
    require(fingerprint(archive,a)==initial,"archive changed during verification")
    return result

def build(archive,index,max_notes=ghx.DEFAULT_LIMIT):
    dest=Path(index);require(not dest.exists() and not dest.is_symlink(),"destination exists")
    source=binding(archive);initial=fingerprint(archive)
    validate_paged.validate(archive,max_notes)
    with tempfile.TemporaryDirectory(prefix=".ghxi-",dir=dest.parent) as tmp:
        path=Path(tmp)/"index.ghxi"
        with paged.PagedReader(archive) as reader,path.open("wb") as out:
            require(reader.indexed,"hierarchy requires indexed paged GHX")
            out.write(HEADER)
            def walk(lo,hi):
                if hi-lo==1:bounds=page_bounds(reader,lo);children=b""
                else:
                    mid=(lo+hi)//2
                    left,ab=walk(lo,mid);right,bb=walk(mid,hi)
                    bounds=merge(ab,bb);children=REF.pack(*left)+REF.pack(*right)
                payload=bytearray()
                for value in bounds:
                    token=str(ti.normalized(value)).encode("ascii")
                    ti.number(token.decode("ascii"))
                    require(0<len(token)<=ti.MAX_TOKEN,"invalid hierarchy token")
                    payload+=struct.pack("<I",len(token))+token
                payload+=children
                require(len(payload)<=ghx.MAX_BLOCK,"hierarchy node exceeds limit")
                ref=(out.tell(),len(payload),ghx.digest(payload));out.write(payload)
                return ref,bounds
            root=walk(0,reader.page_count)[0] if reader.page_count else EMPTY
            out.write(FOOTER.pack(b"GHIE",*source,initial,reader.page_count,reader.page_rows,*root))
        verify(archive,path,max_notes)
        require(fingerprint(archive)==initial,"archive changed during build")
        os.link(path,dest)

def embed(archive,output,max_notes=ghx.DEFAULT_LIMIT):
    dest=Path(output);require(not dest.exists() and not dest.is_symlink(),"destination exists")
    with tempfile.TemporaryDirectory(prefix=".ghxh-",dir=dest.parent) as tmp:
        index=Path(tmp)/"index.ghxi";path=Path(tmp)/"embedded.ghx"
        build(archive,index,max_notes)
        a=Path(archive).stat().st_size;i=index.stat().st_size
        with path.open("wb") as out:
            copy_prefix(archive,out,a);copy_prefix(index,out,i)
            out.write(TRAILER.pack(b"GHXH",1,a,i))
        verify(path,max_notes=max_notes)
        require(fingerprint(archive)==fingerprint(path,a),"archive changed during embedding")
        os.link(path,dest)

def extract(path,output,max_notes=ghx.DEFAULT_LIMIT):
    dest=Path(output);require(not dest.exists() and not dest.is_symlink(),"destination exists")
    verify(path,max_notes=max_notes)
    a,_=extent(path);initial=fingerprint(path,a)
    with tempfile.TemporaryDirectory(prefix=".ghxh-",dir=dest.parent) as tmp:
        copy=Path(tmp)/"archive.ghx"
        with copy.open("wb") as out:copy_prefix(path,out,a)
        require(fingerprint(copy)==initial,"extracted prefix differs")
        validate_paged.validate(copy,max_notes)
        os.link(copy,dest)

def raw_query_block(reader,id,start,stop,overlap,emit,budget):
    codec,count,size,checksum,payload=reader.block_payload(id)
    require(count<=budget,"block exceeds note budget")
    raw=reader.decode_payload(codec,payload,size)
    require(ghx.digest(raw)==checksum and len(raw)==size,"block hash mismatch")
    p=found=matched=0;previous=-1;bounds=ti.Bounds()
    while p<len(raw):
        begin=p
        require(len(raw)-p>=8,"truncated raw record")
        section,n=ghx.RECORD.unpack_from(raw,p);p+=8
        require(0<n<=ghx.MAX_NOTE and n<=len(raw)-p and previous<=section<len(reader.sections)
                and "sectionNotes" in reader.sections[section],"invalid raw record")
        note=ghx.decode_json(raw[p:p+n]);p+=n;found+=1;previous=section
        ghx.validate_note(note);bounds.add(note)
        require(found<=count,"block count exceeded")
        t=ti.number(note[0]);e=ti.endpoint(t,note[2])
        if t<stop and (t>=start or (overlap and start<e)):
            matched+=1
            require(matched<=budget,"query result exceeds note budget")
            emit(raw[begin:p])
    require(found==count and (bounds.low,bounds.high,bounds.end)==reader.temporal[id],"invalid block count or bounds")
    return matched

def query(archive,index,start,stop,emit,*,trusted=False,overlap=False,max_notes=ghx.DEFAULT_LIMIT):
    require(trusted,"query requires previously verified immutable file(s)")
    require(type(max_notes) is int and 0<=max_notes<2**64,"invalid note budget")
    lo,hi=ti.number(start),ti.number(stop);require(lo<=hi,"reversed interval")
    a,i=(extent(archive) if index is None else (None,None))
    stats=dict(nodes=0,pages=0,blocks=0,notes=0)
    with paged.PagedReader(archive,logical_size=a,trust_directory=True) as reader,open(archive if index is None else index,"rb") as f:
        require(reader.total<=max_notes,"declared note budget exceeded")
        tree=Tree(f,reader,binding(archive,a),a or 0,i)
        def walk(ref,first,last,ceiling):
            bounds,left,right=tree.node(ref,last-first>1,ceiling);stats["nodes"]+=1
            if not candidate(bounds,lo,hi,overlap):return
            if last-first>1:
                mid=(first+last)//2;walk(left,first,mid,right[0]);walk(right,mid,last,ref[0]);return
            stats["pages"]+=1
            require(bounds==page_bounds(reader,first),"hierarchy page bounds mismatch")
            for j,(_,b) in enumerate(reader.page(first)):
                if candidate(b,lo,hi,overlap):
                    stats["blocks"]+=1
                    def output(data):
                        require(stats["notes"]<max_notes,"query result exceeds note budget")
                        emit(data);stats["notes"]+=1
                    raw_query_block(reader,first*tree.width+j,lo,hi,overlap,output,max_notes)
        if tree.pages and lo<hi:walk(tree.root,0,tree.pages,tree.end)
    return stats

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest="command",required=True)
    for name in ("build","verify","embed","extract","verify-embedded","range","overlap","embedded-range","embedded-overlap"):
        p=commands.add_parser(name);p.add_argument("archive")
        if name in ("build","verify","range","overlap"):p.add_argument("index")
        if name in ("embed","extract"):p.add_argument("output")
        if name in ("range","overlap","embedded-range","embedded-overlap"):
            p.add_argument("begin");p.add_argument("end")
            p.add_argument("--trusted-index",action="store_true");p.add_argument("--stats",action="store_true")
        p.add_argument("--max-notes",type=int,default=ghx.DEFAULT_LIMIT)
    a=parser.parse_args()
    try:
        if a.command=="build":build(a.archive,a.index,a.max_notes)
        elif a.command=="verify":verify(a.archive,a.index,a.max_notes)
        elif a.command=="embed":embed(a.archive,a.output,a.max_notes)
        elif a.command=="extract":extract(a.archive,a.output,a.max_notes)
        elif a.command=="verify-embedded":verify(a.archive,max_notes=a.max_notes)
        else:
            report=query(a.archive,getattr(a,"index",None),a.begin,a.end,sys.stdout.buffer.write,
                         trusted=a.trusted_index,overlap=a.command.endswith("overlap"),max_notes=a.max_notes)
            sys.stdout.buffer.flush()
            if a.stats:print(json.dumps(report),file=sys.stderr)
            return
        print(json.dumps({"valid":True}))
    except (ValueError,OSError,OverflowError,struct.error) as error:
        parser.exit(1,f"GHX: {error}\n")
if __name__=="__main__":main()
