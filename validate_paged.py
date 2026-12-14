"""Independent revision 3 validator. Does not import ghx or ghx_paged."""
import hashlib
import os
import struct
import zlib
from decimal import Decimal
from ghx_limits import manifest_budget
from validate_ghx import require,read_exact,load_json,decode,temporal_number,temporal_end,inverse_columns


def expand(stored,n):
    if len(stored)==n:return stored
    require(0<len(stored)<n,"invalid page compressed size")
    z=zlib.decompressobj();raw=z.decompress(stored,n+1)
    require(len(raw)==n and z.eof and not z.unused_data and not z.unconsumed_tail,"invalid compressed page")
    return raw


def decode_page(data,first,count,indexed):
    if data[:4]!=b"PGD1":return load_json(data)
    cursor=4
    def var():
        nonlocal cursor
        result=0
        for j in range(10):
            require(cursor<len(data),"truncated compact integer")
            b=data[cursor];cursor+=1
            require(j<9 or b<=1,"compact integer overflow")
            result+=(b%128)*128**j
            if b<128:
                require(not j or b!=0,"noncanonical compact integer")
                return result
        raise ValueError("unterminated compact integer")
    entries=[[first]]
    for _ in range(count-1):
        gap=var();offset=entries[-1][0]+gap
        require(gap>0 and offset<2**64,"invalid compact gap")
        entries.append([offset])
    if indexed:
        for e in entries:e.append([])
        for _ in range(3):
            for e in entries:
                size=var()
                require(0<size<=1024**2 and size<=len(data)-cursor,"invalid compact bound")
                e[1].append(data[cursor:cursor+size].decode("ascii"));cursor+=size
    require(cursor==len(data),"trailing compact bytes")
    return entries


def trained(data,expected,models):
    require(type(expected) is int and 0<expected<=8*1024**2 and 0<len(data)<=8*1024**2,"invalid trained block extent")
    require(type(models) is list and len(models)==5 and all(type(f) is list and len(f)==256 and all(type(x) is int and 1<=x<=4096 for x in f) and sum(f)==4096 for f in models),"invalid trained bank")
    pos=0
    def take(n):
        nonlocal pos
        require(0<=n<=len(data)-pos,"truncated trained stream")
        out=data[pos:pos+n];pos+=n;return out
    def var():
        n=0
        for i in range(10):
            b=take(1)[0]
            require(i<9 or b<=1,"trained integer overflow")
            n+=(b%128)*128**i
            if b<128:
                require(not i or b,"noncanonical trained integer")
                return n
        raise ValueError("unterminated trained integer")
    rows=var();require(0<rows<=expected//8,"invalid trained rows")
    entries=[];total=24
    for _ in range(5):
        codec=take(1)[0];n=var();stored=var() if codec else n
        total+=n
        require(codec in (0,1,27) and rows<=n and 0<stored<=n and total<=8*1024**2,"invalid trained directory")
        entries.append((codec,n,stored))
    columns=[]
    for i,(codec,n,stored) in enumerate(entries):
        payload=take(stored)
        if codec==27:
            table=struct.pack("<H",256)+b"".join(struct.pack("<BH",b,f) for b,f in enumerate(models[i]))
            payload=decode(9,table+payload,n)
        else:payload=decode(codec,payload,n)
        columns.append(payload)
    require(pos==len(data),"trailing trained data")
    return inverse_columns(struct.pack("<6I",rows,*map(len,columns))+b"".join(columns),expected)


class SectionPages:
    """Independent validation and single-page cache; no reference reader import."""
    def __init__(self,f,root,start,block_directory_end):
        self.f=f
        self.count,self.rows,self.begin,self.directory=(root[k] for k in ("section_count","section_rows","section_start","section_directory"))
        require(all(type(x) is int for x in (self.count,self.rows,self.begin,self.directory)) and
                0<=self.count<=2**32 and 1<=self.rows<=4096 and
                block_directory_end==self.begin<=self.directory<=start,"invalid section bounds")
        self.pages=(self.count+self.rows-1)//self.rows
        require(self.directory+48*self.pages==start,"invalid section directory extent")
        h=hashlib.sha256();pos=self.begin;f.seek(self.directory)
        for _ in range(self.pages):
            entry=read_exact(f,48);h.update(entry)
            offset,stored,raw,_=struct.unpack("<QII32s",entry)
            require(offset==pos and 0<stored<=raw<=8*1024**2 and stored<=self.directory-pos,"invalid section entry")
            pos+=stored
        require(pos==self.directory and h.hexdigest()==root["section_directory_sha256"],"invalid section directory hash")
        self.cached=-1;self.values=[]
        digest=hashlib.sha256()
        for i in range(self.pages):
            data,values=self.read_page(i)
            digest.update(struct.pack("<Q",len(data)));digest.update(data)
        self.digest=digest.hexdigest()

    def read_page(self,i):
        self.f.seek(self.directory+i*48)
        pos,stored,raw,checksum=struct.unpack("<QII32s",read_exact(self.f,48))
        self.f.seek(pos);data=read_exact(self.f,stored)
        require(hashlib.sha256(data).digest()==checksum,"bad section page hash")
        data=expand(data,raw);values=load_json(data)
        require(type(values) is list and len(values)==min(self.rows,self.count-i*self.rows) and
                all(type(s) is dict and ("sectionNotes" not in s or s["sectionNotes"]==[]) for s in values),
                "invalid section page skeleton")
        return data,values

    def __len__(self):return self.count

    def __getitem__(self,i):
        require(0<=i<self.count,"invalid section ordinal")
        p,j=divmod(i,self.rows)
        if p!=self.cached:
            _,self.values=self.read_page(p);self.cached=p
        return self.values[j]


class GroupEntries:
    """Independent streaming group table and page-entry validator."""
    def __init__(self,f,start,end,pages,width,expected):
        require(type(width) is int and width in (16,64,256),"invalid group width")
        self.f=f;self.start=start;self.end=end;self.pages=pages;self.width=width
        self.groups=(pages+width-1)//width;self.table=self.groups*48;self.cached=-1
        require(self.table<=end-start,"invalid group table extent")
        h=hashlib.sha256();pos=self.table
        for i in range(self.groups):
            f.seek(start+48*i);data=read_exact(f,48);h.update(data)
            offset,stored,raw,_=struct.unpack("<QII32s",data)
            require(offset==pos and 0<stored<=raw<=8*1024**2 and stored<=end-start-pos,"invalid group extent")
            pos+=stored
        require(pos==end-start and h.hexdigest()==expected,"invalid group table digest")
    def entry(self,i):
        require(0<=i<self.pages,"invalid group page index")
        group,j=divmod(i,self.width)
        if group!=self.cached:
            f=self.f;f.seek(self.start+48*group)
            pos,stored,raw,digest=struct.unpack("<QII32s",read_exact(f,48))
            require(self.table<=pos<=self.end-self.start and 0<stored<=raw<=8*1024**2 and stored<=self.end-self.start-pos,"invalid group extent")
            f.seek(self.start+pos);data=read_exact(f,stored)
            require(hashlib.sha256(data).digest()==digest,"group hash mismatch")
            it=iter(expand(data,raw))
            def byte():
                b=next(it,None);require(b is not None,"truncated group");return b
            def var():
                u=0
                for k in range(10):
                    b=byte();require(k<9 or b<=1,"group integer overflow")
                    u+=(b%128)*128**k
                    if b<128:
                        require(k==0 or b!=0,"noncanonical group integer");return u
                raise ValueError("unterminated group integer")
            offset=var();first=0;result=[]
            for _ in range(min(self.width,self.pages-group*self.width)):
                delta=var();stored=var();raw=stored+var();first+=delta
                require(delta>0 and first<2**64 and 0<stored<=raw<=8*1024**2 and offset+stored<2**64,"invalid group entry")
                result.append((offset,first,stored,raw,bytes(byte() for _ in range(32))))
                offset+=stored
            require(next(it,None) is None,"trailing group bytes")
            self.cached=group;self.rows=result
        return self.rows[j]


def validate(path,max_notes=10_000_000,*,logical_size=None,reuse_decoded_blocks=True,cache_note_checks=False):
    require(type(max_notes) is int and 0<=max_notes<2**64,"invalid note budget")
    with open(path,"rb") as f:
        magic,revision=struct.unpack("<4sI",read_exact(f,8))
        require(magic==b"GHX1" and revision in (3,4,5,6,7,8),"unsupported paged header")
        wire_revision=revision
        size=f.seek(0,os.SEEK_END)
        if logical_size is not None:
            require(type(logical_size) is int and 60<=logical_size<=size,"invalid logical archive extent")
            size=logical_size
        require(size>=60,"short archive")
        f.seek(size-52)
        tag,start,length,checksum=struct.unpack("<4sQQ32s",read_exact(f,52))
        require(tag==(b"GHP8" if revision==8 else b"GHP7" if revision==7 else b"GHP6" if revision in (6,7) else b"GHP5" if revision in (5,7) else b"GHP4" if revision==4 else b"GHP3") and 8<=start and 9<length<=manifest_budget()+9 and start+length+52==size,"bad root extent")
        f.seek(start);stored=read_exact(f,length)
        require(hashlib.sha256(stored).digest()==checksum,"bad root hash")
        mode,n=struct.unpack_from("<BQ",stored)
        require(mode in (0,1) and 0<n<=manifest_budget(),"invalid root envelope")
        require((len(stored)-9==n) if mode==0 else (len(stored)-9<n),"invalid root storage")
        root=load_json(expand(stored[9:],n))
        keys={"chart","notes","blocks","page_rows","block_end","directory","directory_sha256","indexed"}
        if wire_revision==8:
            require(type(root) is dict and type(root.get("base_revision")) is int and root["base_revision"] in (4,5,6,7),"invalid base revision")
            revision=root["base_revision"];keys.update(("base_revision","directory_groups"))
        if revision in (5,7):keys.add("models")
        if revision in (6,7):keys.update(("section_count","section_rows","section_start","section_directory","section_directory_sha256"))
        require(type(root) is dict and set(root)==keys,"invalid root")
        models=root.get("models")
        if revision in (5,7):
            require(type(models) is list and len(models)==5,"invalid model bank")
            for frequencies in models:
                require(type(frequencies) is list and len(frequencies)==256 and
                        all(type(x) is int and 1<=x<=4096 for x in frequencies) and
                        sum(frequencies)==4096,"invalid trained frequencies")
        chart=root["chart"]
        require(type(chart) is dict and type(chart.get("song")) is dict,"invalid chart")
        sections=chart["song"].get("notes")
        require(type(sections) is list and all(type(x) is dict and ("sectionNotes" not in x or x["sectionNotes"]==[]) for x in sections),"invalid skeleton")
        expected,blocks,rows,end,directory=(root[k] for k in ("notes","blocks","page_rows","block_end","directory"))
        require(all(type(x) is int and 0<=x<2**64 for x in (expected,blocks,rows,end,directory)),"invalid root integers")
        indexed=root["indexed"]
        require(type(indexed) is bool and expected<=max_notes and 1<=rows<=4096 and 8<=end<=directory<=start,"invalid root limits")
        pages=(blocks+rows-1)//rows
        directory_end=root["section_start"] if revision in (6,7) else start
        require(type(directory_end) is int and directory<=directory_end<=start and (wire_revision==8 or directory+56*pages==directory_end) and blocks<=(end-8)//(36 if revision>=4 else 53) and blocks<=expected,"invalid directory extent")
        require(blocks or (end==8 and expected==0),"invalid empty file")
        groups=GroupEntries(f,directory,directory_end,pages,root["directory_groups"],root["directory_sha256"]) if wire_revision==8 else None
        def page_entry(i):
            if groups is not None:return groups.entry(i)
            f.seek(directory+56*i);return struct.unpack("<QQII32s",read_exact(f,56))
        h=hashlib.sha256();page_pos=end;previous=7
        for i in range(pages):
            row=page_entry(i);h.update(struct.pack("<QQII32s",*row))
            pos,first,stored_len,raw_len,_=row
            require(pos==page_pos and 0<stored_len<=raw_len<=8*1024**2 and previous<first<end and (i!=0 or first==8),"invalid directory entry")
            page_pos+=stored_len;previous=first
        require(page_pos==directory and (groups is not None or h.hexdigest()==root["directory_sha256"]),"directory hash or length mismatch")
        if revision in (6,7):
            require(not sections,"section-paged root notes must be empty")
            sections=SectionPages(f,root,start,directory_end)
        physical=8;previous_section=-1;total=0;record_digest=hashlib.sha256()
        cached_key=None;cached_raw=None
        # The strict importer disables block reuse. It may cache the syntax
        # verdict and exact temporal bounds of short immutable JSON arrays.
        # Every record still contributes its own bytes, section, bounds and
        # count, including on an exact cache hit.
        checked = {}
        for i in range(pages):
            pos,first,stored_len,raw_len,checksum=page_entry(i)
            require(first==physical,"page first block mismatch")
            f.seek(pos);stored=read_exact(f,stored_len)
            require(hashlib.sha256(stored).digest()==checksum,"bad page hash")
            entries=decode_page(expand(stored,raw_len),first,min(rows,blocks-i*rows),indexed)
            require(type(entries) is list and len(entries)==min(rows,blocks-i*rows),"invalid page row count")
            if i+1<pages:
                next_page=page_entry(i+1)[1]
            else:next_page=end
            for row_index,entry in enumerate(entries):
                require(type(entry) is list and len(entry)==(2 if indexed else 1) and type(entry[0]) is int and entry[0]==physical,"invalid block offset")
                bounds=None
                if indexed:
                    b=entry[1]
                    require(type(b) is list and len(b)==3 and all(type(x) is str for x in b),"invalid temporal entry")
                    bounds=tuple(map(temporal_number,b))
                    require(bounds[0]<=bounds[1]<=bounds[2],"invalid temporal ordering")
                limit=next_page
                if row_index+1<len(entries):
                    nxt=entries[row_index+1]
                    require(type(nxt) is list and len(nxt)==(2 if indexed else 1) and type(nxt[0]) is int,"invalid next offset")
                    limit=nxt[0]
                require(physical<limit<=end,"invalid block extent")
                f.seek(physical)
                if revision>=4:
                    require(limit-physical>=36,"short compact block")
                    codec=read_exact(f,1)[0]
                    def var():
                        n=0
                        for j in range(4):
                            require(f.tell()<limit-32,"truncated compact integer")
                            b=read_exact(f,1)[0];n+=(b%128)*128**j
                            if b<128:
                                require(not j or b,"noncanonical compact integer")
                                return n
                        raise ValueError("oversized compact integer")
                    declared=var();raw_size=var();checksum=read_exact(f,32)
                    packed_size=limit-f.tell()
                else:
                    require(limit-physical>=52,"truncated block")
                    header=read_exact(f,52)
                    require(header[:4]==b"BLK1" and header[5:8]==b"\0\0\0","bad block header")
                    declared,raw_size,packed_size=struct.unpack_from("<III",header,8)
                    codec=header[4];checksum=header[20:52]
                require(0<raw_size<=8*1024**2 and 0<packed_size<=8*1024**2 and 0<declared<=raw_size//8 and f.tell()+packed_size==limit,"bad block size")
                payload=read_exact(f,packed_size)
                if codec==27:require(revision in (5,7),"trained codec outside revision 5/7")
                key=(codec,raw_size,payload)
                if reuse_decoded_blocks and key==cached_key:raw=cached_raw
                else:raw=trained(payload,raw_size,models) if codec==27 else decode(codec,payload,raw_size)
                require(hashlib.sha256(raw).digest()==checksum,"block hash mismatch")
                if reuse_decoded_blocks:cached_key,cached_raw=key,raw
                record_digest.update(raw)
                cursor=found=0;low=high=latest=None
                while cursor<len(raw):
                    require(cursor+8<=len(raw),"truncated record")
                    section,n=struct.unpack_from("<II",raw,cursor);cursor+=8
                    require(0<n<=1024**2 and cursor+n<=len(raw) and previous_section<=section<len(sections) and "sectionNotes" in sections[section],"invalid record extent")
                    text=bytes(raw[cursor:cursor+n]);cursor+=n
                    cacheable=cache_note_checks and n<=128
                    verdict=checked.get(text) if cacheable else None
                    if verdict is None:
                        note=load_json(text)
                        require(type(note) is list and len(note)>=3 and type(note[0]) in (int,Decimal) and type(note[1]) is int and type(note[2]) in (int,Decimal),"invalid note")
                        verdict=(temporal_number(str(note[0])),temporal_end(note)) if indexed else ()
                        if cacheable:
                            if len(checked)==4096:
                                checked.clear()
                            checked[text]=verdict
                    if indexed:
                        t,e=verdict
                        low=t if low is None else min(low,t)
                        high=t if high is None else max(high,t)
                        latest=e if latest is None else max(latest,e)
                    previous_section=section;found+=1;total+=1
                    require(total<=expected and total<=max_notes,"count exceeded")
                require(found==declared and (not indexed or bounds==(low,high,latest)),"block count or bounds mismatch")
                physical=limit
        require(physical==end and total==expected,"final extent or count mismatch")
        result={"actual_notes":total,"blocks":blocks,"pages":pages,"record_sha256":record_digest.hexdigest(),"valid":True}
        if revision in (6,7):result.update(section_count=len(sections),section_page_sha256=sections.digest)
        return result
