"""Revision 8: authenticated grouped directory, with base layout 4/5/6/7."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import tempfile
import zlib
import ghx
import ghx_columns as c

ENTRY=struct.Struct("<QII32s")
PAGE=struct.Struct("<QQII32s")
WIDTHS=(16,64,256)

def encode_group(rows):
    if not 1<=len(rows)<=256:ghx.fail("invalid directory group rows")
    out=bytearray();c.put(out,rows[0][0]);previous=0;pos=rows[0][0]
    for offset,first,stored,raw,h in rows:
        if offset!=pos or not previous<first<2**64 or not 0<stored<=raw<=ghx.MAX_BLOCK or len(h)!=32:
            ghx.fail("invalid source directory entry")
        c.put(out,first-previous);c.put(out,stored);c.put(out,raw-stored);out+=h
        previous=first;pos+=stored
    return bytes(out)

def decode_group(data,count):
    if not 1<=count<=256 or not 0<len(data)<=ghx.MAX_BLOCK:ghx.fail("invalid directory group size")
    cur=c.Cursor(data);pos=cur.var();first=0;rows=[]
    for _ in range(count):
        delta=cur.var();stored=cur.var();raw=stored+cur.var()
        first+=delta
        if not delta or first>=2**64 or not 0<stored<=raw<=ghx.MAX_BLOCK or pos+stored>=2**64:
            ghx.fail("invalid directory group entry")
        rows.append((pos,first,stored,raw,cur.take(32)));pos+=stored
    if not cur.done():ghx.fail("trailing directory group bytes")
    return rows

class Directory:
    def __init__(self,f,start,end,pages,width,page_start,expected,trust=False):
        if type(width) is not int or width not in WIDTHS:ghx.fail("invalid directory group width")
        self.f=f;self.start=start;self.end=end;self.pages=pages;self.width=width
        self.groups=(pages+width-1)//width;self.table=self.groups*ENTRY.size
        self.page_start=page_start;self.cached=-1;self.rows=[]
        if not start<=end or self.table>end-start:ghx.fail("invalid group table extent")
        if not trust:
            h=hashlib.sha256();next_pos=self.table
            for i in range(self.groups):
                f.seek(start+i*ENTRY.size);data=ghx.exact_read(f,ENTRY.size);h.update(data)
                pos,stored,raw,_=ENTRY.unpack(data)
                if pos!=next_pos or not 0<stored<=raw<=ghx.MAX_BLOCK or stored>end-start-pos:
                    ghx.fail("invalid group extent")
                next_pos+=stored
            if next_pos!=end-start or h.hexdigest()!=expected:ghx.fail("group table hash or extent mismatch")
        if not self.groups and start!=end:ghx.fail("invalid empty directory")
    def entry(self,i):
        if not 0<=i<self.pages:ghx.fail("invalid directory page index")
        group,j=divmod(i,self.width)
        if self.cached!=group:
            from ghx_paged import expand
            f=self.f;f.seek(self.start+group*ENTRY.size)
            pos,stored,raw,digest=ENTRY.unpack(ghx.exact_read(f,ENTRY.size))
            if not self.table<=pos<=self.end-self.start or not 0<stored<=raw<=ghx.MAX_BLOCK or stored>self.end-self.start-pos:
                ghx.fail("invalid group extent")
            if group==0 and pos!=self.table:ghx.fail("invalid first group offset")
            if group+1<self.groups:
                next_pos=struct.unpack("<Q",ghx.exact_read(f,8))[0]
            else:next_pos=self.end-self.start
            if pos+stored!=next_pos:ghx.fail("invalid next group offset")
            f.seek(self.start+pos);payload=ghx.exact_read(f,stored)
            if ghx.digest(payload)!=digest:ghx.fail("group digest mismatch")
            self.rows=decode_group(expand(payload,raw,stored<raw),min(self.width,self.pages-group*self.width))
            self.cached=group
        return self.rows[j]

def write_directory(reader,out,width):
    """Write existing or grouped entries, using bounded temporary spools."""
    if width not in (0,*WIDTHS):ghx.fail("invalid group width")
    digest=hashlib.sha256()
    if not width:
        for i in range(reader.page_count):
            data=PAGE.pack(*reader.entry(i));out.write(data);digest.update(data)
    else:
        groups=(reader.page_count+width-1)//width;position=groups*ENTRY.size
        with tempfile.TemporaryFile() as body:
            for i in range(0,reader.page_count,width):
                rows=[reader.entry(j) for j in range(i,min(i+width,reader.page_count))]
                raw=encode_group(rows);packed=zlib.compress(raw,9)
                stored=packed if len(packed)<len(raw) else raw
                data=ENTRY.pack(position,len(stored),len(raw),ghx.digest(stored))
                digest.update(data);out.write(data);body.write(stored);position+=len(stored)
            body.seek(0);shutil.copyfileobj(body,out,1<<20)
    return digest.hexdigest()

def reframe(source,destination,widths=WIDTHS,max_notes=ghx.DEFAULT_LIMIT,force=False):
    """Actual complete candidates; retain original on ties unless forced."""
    import ghx_paged as paged
    from ghx_sections import SectionCopy
    import validate_paged
    from train_models import fingerprint
    source=Path(source);dest=Path(destination);ghx.distinct(source,dest)
    if dest.exists() or dest.is_symlink():ghx.fail("destination exists")
    if not widths or any(type(w) is not int or w not in (0,*WIDTHS) for w in widths):
        ghx.fail("invalid group widths")
    initial=fingerprint(source);report=validate_paged.validate(source,max_notes)
    candidates=[]
    with paged.PagedReader(source) as reader,tempfile.TemporaryDirectory(prefix=".ghx-groups-",dir=dest.parent) as tmp:
        base=reader.base_revision
        if base not in (4,5,6,7):ghx.fail("requires revision 4/5/6/7/8")
        selected=None;best=(source.stat().st_size,-1) if not force else None
        for width in sorted(set(widths)):
            candidate=Path(tmp)/"candidate.ghx"
            with candidate.open("wb") as out:
                out.write(ghx.HEADER.pack(b"GHX1",8 if width else base))
                reader.file.seek(8);left=reader.directory-8
                while left:
                    data=ghx.exact_read(reader.file,min(left,1<<20));out.write(data);left-=len(data)
                root=dict(reader.manifest);root.pop("base_revision",None);root.pop("directory_groups",None)
                root["directory_sha256"]=write_directory(reader,out,width)
                if width:root.update(base_revision=base,directory_groups=width)
                if base in (6,7):root.update(SectionCopy(reader.sections).finish(out))
                data=ghx.encode_json(root).encode("utf-8")
                if len(data)>ghx.manifest_budget():ghx.fail("root exceeds budget")
                stored=paged.envelope(data);offset=out.tell();out.write(stored)
                out.write(ghx.FOOTER.pack(b"GHP8" if width else b"GHP"+str(base).encode(),offset,len(stored),ghx.digest(stored)))
                out.flush();os.fsync(out.fileno())
            if validate_paged.validate(candidate,max_notes)!=report:ghx.fail("grouped record verification failed")
            with paged.PagedReader(candidate) as other:
                if other.base_revision!=base or other.root_chart!=reader.root_chart or other.models!=reader.models:
                    ghx.fail("grouped metadata mismatch")
                for i in range(reader.page_count):
                    if reader.entry(i)!=other.entry(i):ghx.fail("page entry changed")
            size=candidate.stat().st_size;candidates.append({"group_width":width,"bytes":size})
            key=(size,width)
            if best is None or key<best:
                best=key;selected=Path(tmp)/"best.ghx";os.replace(candidate,selected)
            else:candidate.unlink()
        if fingerprint(source)!=initial:ghx.fail("source changed")
        if selected is None:
            selected=Path(tmp)/"original.ghx";shutil.copyfile(source,selected)
            if fingerprint(selected)!=initial:ghx.fail("source copy changed")
        os.link(selected,dest)
    return {"actual_notes":report["actual_notes"],"bytes":dest.stat().st_size,"source_bytes":source.stat().st_size,
            "group_width":best[1],"candidates":candidates,"record_sha256":report["record_sha256"],"valid":True}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("source");p.add_argument("destination")
    p.add_argument("--widths",type=int,nargs="+",default=WIDTHS)
    p.add_argument("--max-notes",type=int,default=ghx.DEFAULT_LIMIT);p.add_argument("--force",action="store_true")
    a=p.parse_args();print(json.dumps(reframe(a.source,a.destination,tuple(a.widths),a.max_notes,a.force)))
if __name__=="__main__":main()
