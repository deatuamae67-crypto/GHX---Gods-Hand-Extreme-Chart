"""Direct THR (numbered TBL v1) / GHX conversion, with explicit record counts."""
import argparse
from decimal import Decimal
import hashlib
import json
import math
import lzma
import os
from pathlib import Path
import struct
import tempfile
import zipfile
import zlib

import ghx
import ghx_index
import validate_ghx

HEADER = struct.Struct("<4sHHddII")
NOTE = struct.Struct("<dfHH")
SECTION = struct.Struct("<dIIddII")
EXACT = struct.Struct("<dd")
MAX_ROWS = 1 << 22
MAX_ENTRY = 32 + MAX_ROWS*16
MAX_SECTIONS = 1_000_000
MAX_FILES = 100_000
MAX_COUNT = 1 << 53
MASK = (1 << 64)-1
FILTER_ROWS = 65536
FIELDS = (("mustHitSection",1,16),("changeBPM",2,32),
          ("altAnim",4,64),("gfSection",8,128))
SEC_KEYS = {"sectionNotes","sectionBeats","bpm"} | {x[0] for x in FIELDS}


def require(ok, message):
    if not ok:
        ghx.fail(message)


def integer(x, maximum=MAX_COUNT):
    require(type(x) is int and 0 <= x <= maximum, "invalid THR integer")
    return x


def float_count(x, maximum=MAX_COUNT):
    require(math.isfinite(x) and 0 <= x <= maximum and x.is_integer(), "invalid THR count")
    return int(x)


def decimal(x):
    require(math.isfinite(x), "nonfinite THR value")
    return Decimal('-0.0') if x == 0 and math.copysign(1,x)<0 else Decimal.from_float(x)


def binary64(x):
    require(type(x) in (int, Decimal), "non-numeric THR field")
    try:
        f = float(x)
    except OverflowError as exc:
        raise ValueError("THR binary64 overflow") from exc
    require(math.isfinite(f) and Decimal.from_float(f) == x,
            "value not exactly representable in THR binary64")
    return f


def planes(data, width, reverse=False):
    require(len(data)%width == 0, "invalid filter data")
    out = bytearray(len(data))
    for base in range(0,len(data)//width,FILTER_ROWS):
        n = min(FILTER_ROWS,len(data)//width-base)
        off = base*width
        previous = 0
        for i in range(n):
            pos = off+i*width
            if reverse:
                delta = sum(data[off+k*n+i] << (8*k) for k in range(8))
                previous = (previous+delta)&MASK
                struct.pack_into("<Q",out,pos,previous)
                for k in range(8,width):
                    out[pos+k] = data[off+k*n+i]
            else:
                value = struct.unpack_from("<Q",data,pos)[0]
                delta = (value-previous)&MASK
                previous = value
                for k in range(8):
                    out[off+k*n+i] = (delta>>(8*k))&255
                for k in range(8,width):
                    out[off+k*n+i] = data[pos+k]
    return bytes(out)


def table(tag,width,raw,first=0,flags=0):
    require(len(raw)%width == 0,"invalid table records")
    body = planes(raw,width) if flags&1 else raw
    return HEADER.pack(tag,1,width,len(raw)//width,first,flags,0)+body


def parse_table(data,tag,width,maximum,allowed_flags):
    require(len(data)>=HEADER.size,"truncated THR table")
    magic,version,record_size,n,first,flags,reserved=HEADER.unpack_from(data)
    require(magic==tag and version==1 and record_size==width and
            flags&~allowed_flags==0 and reserved==0,"unsupported THR table header")
    count=float_count(n,maximum)
    first=float_count(first)
    require(len(data)==HEADER.size+count*width,"THR table count/length mismatch")
    raw=data[HEADER.size:]
    return (planes(raw,width,True) if flags&1 else raw),count,first,flags


class ThrReader:
    def __init__(self,path,part=0,max_notes=ghx.DEFAULT_LIMIT):
        self.zip=zipfile.ZipFile(path)
        try:
            self.open(part,max_notes)
        except BaseException:
            self.zip.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self,*args):
        self.zip.close()

    def read(self,name,limit):
        require(name in self.entries,"missing THR entry: "+name)
        info=self.entries[name]
        require(not info.flag_bits&1 and 0 <= info.file_size <= limit and
                0 <= info.compress_size <= limit+(1<<20),"encrypted or oversized THR entry")
        require(info.compress_type in (0,8,14,93),"unsupported THR ZIP compression")
        with open(self.zip.filename,"rb") as f:
            f.seek(info.header_offset)
            head=ghx.exact_read(f,30)
            flags,method=struct.unpack_from("<HH",head,6)
            require(head[:4]==b"PK\x03\x04" and method==info.compress_type and
                    flags==info.flag_bits,"invalid ZIP local header")
            names,extra=struct.unpack_from("<HH",head,26)
            local_name=ghx.exact_read(f,names).decode("utf-8" if flags&2048 else "cp437")
            require(local_name==info.orig_filename,"ZIP local name mismatch")
            f.seek(extra,1)
            require(f.tell()+info.compress_size<=self.zip.start_dir,
                    "ZIP entry overlaps central directory")
            packed=ghx.exact_read(f,info.compress_size)
        n=info.file_size
        if method==0:
            data=packed
        elif method==8:
            decoder=zlib.decompressobj(-15)
            data=decoder.decompress(packed,n+1)
            require(decoder.eof and not decoder.unused_data and not decoder.unconsumed_tail,
                    "invalid or oversized DEFLATE entry")
        elif method==14:
            require(len(packed)>=9 and struct.unpack_from("<H",packed,2)[0]==5,
                    "invalid ZIP LZMA properties")
            prop=packed[4]
            dictionary=struct.unpack_from("<I",packed,5)[0]
            require(prop<225 and dictionary<=128<<20,"unsupported LZMA properties")
            lc=prop%9;lp=(prop//9)%5;pb=prop//45
            require(lc+lp<=4,"unsupported LZMA context properties")
            decoder=lzma.LZMADecompressor(format=lzma.FORMAT_RAW,filters=[
                {"id":lzma.FILTER_LZMA1,"dict_size":max(4096,dictionary),"lc":lc,"lp":lp,"pb":pb}])
            data=decoder.decompress(packed[9:],max_length=n+1)
            require(not decoder.unused_data and (decoder.eof or
                    (not flags&2 and decoder.needs_input)),"invalid LZMA stream termination")
        else:
            require(ghx.zstd is not None,"install requirements-codecs.txt for THR Zstandard")
            params=ghx.zstd.get_frame_parameters(packed)
            require(params.window_size<=MAX_ENTRY and params.dict_id==0 and
                    params.content_size==n,"unsupported Zstandard frame parameters")
            data=ghx.zstd.ZstdDecompressor().decompress(packed,max_output_size=n,
                                                        allow_extra_data=False)
        require(len(data)==n and zlib.crc32(data)==info.CRC,"THR ZIP length/CRC mismatch")
        return data

    def open(self,part,max_notes):
        integer(max_notes)
        infos=self.zip.infolist()
        require(len(infos)<=MAX_FILES+100,"too many THR ZIP entries")
        self.entries={i.filename:i for i in infos}
        require(len(self.entries)==len(infos),"duplicate THR ZIP names")
        metas=[n for n in self.entries if "/" not in n and n.lower().endswith("-metadata.json")]
        require(len(metas)==1,"expected exactly one THR metadata entry")
        meta=ghx.decode_json(self.read(metas[0],ghx.manifest_budget()))
        tbl=meta["tbl"]
        require(type(tbl) is dict and tbl.get("format")==1 and tbl.get("minReader",1)==1,
                "unsupported TBL revision")
        parts=tbl["parts"]
        require(type(parts) is list and 0<=part<len(parts),"invalid THR part")
        p=parts[part]
        self.total=integer(p["noteCount"])
        require(self.total<=max_notes,"THR note budget exceeded")
        self.files=integer(p["noteFiles"],MAX_FILES)
        self.per_file=integer(p["notesPerFile"],MAX_ROWS)
        require(self.per_file>0 and self.files==(self.total+self.per_file-1)//self.per_file,
                "THR note file count mismatch")
        require(type(p.get("prefix","")) is str,"invalid THR prefix")
        self.prefix="notes/"+p.get("prefix","")
        require(type(p.get("prefix","")) is str and ".." not in self.prefix.split("/") and
                "\\" not in self.prefix,"invalid THR prefix")
        require(integer(p.get("extras",0))==0 and self.prefix+"extras.bin" not in self.entries,
                "THR extras.bin is not supported; refusing possible data loss")
        self.keys=integer(p["keyCount"],32768)
        require(self.keys>0,"invalid key count")
        actual_files={n for n in self.entries if n.startswith(self.prefix+"notes-") and n.endswith(".bin")}
        require(actual_files=={self.prefix+f"notes-{i:05d}.bin" for i in range(self.files)},
                "unexpected or missing THR note tables")
        self.types=p["types"]
        require(type(self.types) is list and 1<=len(self.types)<=65536 and
                self.types[0] is None and all(type(t) is str and t for t in self.types[1:]),
                "unsupported THR type table")
        song=p.get("song",meta.get("song")) if part else meta.get("song")
        require(type(song) is dict and "notes" not in song,"unsupported THR song metadata")
        self.song=dict(song)
        require(self.song.get("keyCount",self.keys)==self.keys,"inconsistent key count")
        self.song["keyCount"]=self.keys
        if part and "events" in p:
            self.song["events"]=p["events"]
        elif not part:
            events=[n for n in self.entries if "/" not in n and n.lower().endswith("-events.json")]
            require(len(events)<=1,"ambiguous THR events")
            if events:
                ev=ghx.decode_json(self.read(events[0],ghx.manifest_budget()))["song"]["events"]
                require("events" not in self.song or self.song["events"]==ev,"conflicting event lists")
                self.song["events"]=ev
        raw,count,first,_=parse_table(self.read(self.prefix+"sections.bin",32+MAX_SECTIONS*40),
                                      b"TBLS",40,MAX_SECTIONS,1)
        require(first==0 and count==integer(p["sectionCount"],MAX_SECTIONS),"section count mismatch")
        self.counts=[]
        sections=[]
        running=0
        for start,low,flags,beats,bpm,high,reserved in SECTION.iter_unpack(raw):
            require(float_count(start)==running and flags&~1023==0 and reserved==0,
                    "unsupported or inconsistent THR section")
            n=low+(high<<32)
            running+=n
            require(running<=self.total,"THR section total exceeds note count")
            sec={"sectionNotes":[]}
            for field,value,present in FIELDS:
                require(not flags&value or flags&present,"section value without presence bit")
                if flags&present:
                    sec[field]=bool(flags&value)
            if flags&256: sec["sectionBeats"]=decimal(beats)
            if flags&512: sec["bpm"]=decimal(bpm)
            self.counts.append(n)
            sections.append(sec)
        require(running==self.total,"THR section total mismatch")
        self.song["notes"]=sections
        self.chart={"song":self.song}
        self.exact={}
        n_exact=integer(p.get("exactLengths",0),MAX_ROWS)
        name=self.prefix+"lengths.bin"
        if n_exact or name in self.entries:
            raw,n,first,_=parse_table(self.read(name,MAX_ENTRY),b"TBLL",16,MAX_ROWS,0)
            require(n==n_exact and first==0,"THR exact length count mismatch")
            previous=-1
            for index,length in EXACT.iter_unpack(raw):
                i=float_count(index)
                require(previous<i<self.total,"invalid exact length ordinal")
                self.exact[i]=decimal(length)
                previous=i

    def records(self):
        seen=section=0
        left=self.counts[0] if self.counts else 0
        for i in range(self.files):
            name=self.prefix+f"notes-{i:05d}.bin"
            raw,n,first,_=parse_table(self.read(name,MAX_ENTRY),b"TBLN",16,MAX_ROWS,3)
            require(first==seen and n==min(self.per_file,self.total-seen),"THR note table count mismatch")
            for time,length,lane,kind in NOTE.iter_unpack(raw):
                while not left and section+1<len(self.counts):
                    section+=1
                    left=self.counts[section]
                require(left>0 and kind<len(self.types),"invalid THR record section/type")
                note=[decimal(time),lane,self.exact[seen] if seen in self.exact else decimal(length)]
                if kind: note.append(self.types[kind])
                yield section,note
                left-=1
                seen+=1
        require(seen==self.total,"actual THR note count mismatch")


def publish(destination, action):
    dest=Path(destination)
    require(not dest.exists() and not dest.is_symlink(),"destination already exists")
    with tempfile.TemporaryDirectory(prefix=".ghx-thr-",dir=dest.parent) as tmp:
        candidate=Path(tmp)/"candidate"
        result=action(candidate)
        os.link(candidate,dest)
        return result


def import_thr(source,destination,part=0,profile="auto",block_size=None,indexed=None,max_notes=ghx.DEFAULT_LIMIT,compressed_manifest=None):
    if block_size is None:
        block_size = ghx.AUTO_BLOCK if profile in ghx.AUTOMATIC_LAYOUT else 1 << 20
    if indexed is None:
        indexed = profile in ghx.AUTOMATIC_LAYOUT
    if compressed_manifest is None:
        compressed_manifest = profile in ghx.AUTOMATIC_LAYOUT
    require(profile in ghx.PROFILES and 1<=block_size<=ghx.MAX_BLOCK,"invalid GHX settings")
    with ThrReader(source,part,max_notes) as reader:
        def write(path):
            offsets,temporal=[],[]
            raw=bytearray()
            bounds=ghx_index.Bounds()
            count=total=0
            expected=hashlib.sha256()
            with path.open("wb") as out:
                out.write(ghx.HEADER.pack(b"GHX1",2 if indexed else 1))
                def flush():
                    nonlocal count,bounds
                    if not count:return
                    data=bytes(raw)
                    codec,payload=ghx.compress(data,profile)
                    require(ghx.decompress(codec,payload,len(data))==data,"GHX roundtrip mismatch")
                    offsets.append(out.tell())
                    out.write(ghx.BLOCK.pack(b"BLK1",codec,b"\0"*3,count,len(data),len(payload),ghx.digest(data)))
                    out.write(payload)
                    expected.update(data)
                    if indexed:temporal.append(bounds.values())
                    raw.clear();count=0;bounds=ghx_index.Bounds()
                for section,note in reader.records():
                    payload=ghx.encode_json(note).encode()
                    record=ghx.RECORD.pack(section,len(payload))+payload
                    if raw and len(raw)+len(record)>block_size:flush()
                    raw.extend(record);count+=1;total+=1
                    if indexed:bounds.add(note)
                flush()
                require(total==reader.total,"THR count mismatch")
                meta={"chart":reader.chart,"blocks":offsets,"notes":total}
                if indexed:meta["temporal"]=temporal
                manifest=ghx.encode_json(meta).encode()
                require(len(manifest)<=ghx.manifest_budget(),"GHX manifest exceeds limit")
                ghx.write_manifest(out,manifest,compressed_manifest,dictionary=profile in ghx.AUTOMATIC_LAYOUT)
            require(validate_ghx.validate(path,max_notes)["actual_notes"]==total,"GHX validation failed")
            from ghx_edit import raw_block
            actual=hashlib.sha256()
            with ghx.Reader(path) as result:
                for i in range(len(result.offsets)):
                    actual.update(raw_block(result,i,validate_ghx.decode)[1])
            require(expected.digest()==actual.digest(),"GHX record sequence mismatch")
            return total
        return publish(destination,write)


class ZstdZipWriter:
    """Small ZIP64 writer for method 93, avoiding private zipfile write hooks.

    Known entry lengths and CRCs; no descriptors, encryption or split archives.
    Central directory is emitted only after all members have been written.
    """
    def __init__(self,path):
        require(ghx.zstd is not None,"install requirements-codecs.txt for THR Zstandard")
        self.path=path
        self.entries=[]
        self.file=None

    def __enter__(self):
        self.file=open(self.path,"wb")
        return self

    def writestr(self,name,data):
        require(len(self.entries)<MAX_FILES+100,"too many ZIP entries")
        encoded=name.encode("utf-8")
        require(0<len(encoded)<=65535,"invalid ZIP name")
        packed=ghx.zstd.ZstdCompressor(level=19,write_content_size=True,
                                         write_checksum=True).compress(data)
        crc=zlib.crc32(data)
        offset=self.file.tell()
        size,stored=len(data),len(packed)
        # ZIP64 local extra: uncompressed and compressed sizes (u64).
        extra=struct.pack("<HHQQ",1,16,size,stored)
        self.file.write(struct.pack("<4s5H3I2H",b"PK\x03\x04",63,2048,93,0,33,
                                    crc,0xffffffff,0xffffffff,len(encoded),len(extra)))
        self.file.write(encoded+extra)
        self.file.write(packed)
        self.entries.append((encoded,crc,size,stored,offset))

    def __exit__(self,typ,value,tb):
        try:
            if typ is not None:return
            start=self.file.tell()
            for name,crc,size,stored,offset in self.entries:
                extra=struct.pack("<HHQQQ",1,24,size,stored,offset)
                self.file.write(struct.pack("<4s6H3I5H2I",b"PK\x01\x02",63,63,2048,93,0,33,
                                            crc,0xffffffff,0xffffffff,len(name),len(extra),
                                            0,0,0,0,0xffffffff))
                self.file.write(name+extra)
            end=self.file.tell();count=len(self.entries)
            self.file.write(struct.pack("<4sQ2H2I4Q",b"PK\x06\x06",44,63,63,0,0,
                                        count,count,end-start,start))
            self.file.write(struct.pack("<4sIQI",b"PK\x06\x07",0,end,1))
            self.file.write(struct.pack("<4s4H2IH",b"PK\x05\x06",0,0,0xffff,0xffff,
                                        0xffffffff,0xffffffff,0))
        finally:
            self.file.close()


def export_thr(source,destination,per_file=MAX_ROWS,max_notes=ghx.DEFAULT_LIMIT,method=8):
    require(type(per_file) is int and 1<=per_file<=MAX_ROWS,"invalid THR table target")
    require(method in (0,8,14,93),"unsupported THR export compression")
    with ghx.Reader(source) as reader:
        require(reader.total<=min(MAX_COUNT,max_notes) and
                (reader.total+per_file-1)//per_file<=MAX_FILES,"THR note/file limit")
        require(set(reader.chart)=={"song"},"THR cannot preserve extra root metadata")
        song=dict(reader.chart["song"])
        sections=song.pop("notes")
        require(len(sections)<=MAX_SECTIONS,"too many THR sections")
        keys=integer(song.get("keyCount",4),32768)
        require(keys>0,"invalid key count")
        song["keyCount"]=keys
        counts=[0]*len(sections)
        types=[None];ids={}
        exact=bytearray()
        def write(path):
            raw=bytearray();first=0;file_no=0;total=0
            expected=hashlib.sha256()
            writer=(ZstdZipWriter(path) if method==93 else
                    zipfile.ZipFile(path,"w",compression=method,compresslevel=9,allowZip64=True))
            with writer as z:
                def flush():
                    nonlocal first,file_no
                    if not raw:return
                    # Filter only; do not claim chronological ordering.
                    z.writestr(f"notes/notes-{file_no:05d}.bin",table(b"TBLN",16,raw,first,1))
                    first+=len(raw)//16;file_no+=1;raw.clear()
                for section,note in reader.records(max_notes):
                    require(len(note) in (3,4) and (len(note)==3 or
                            type(note[3]) is str and bool(note[3])),
                            "THR cannot preserve arbitrary extra note fields or explicit null types")
                    t=binary64(note[0]);d=binary64(note[2])
                    lane=integer(note[1],65535)
                    kind=0
                    if len(note)==4:
                        name=note[3]
                        if name not in ids:
                            require(len(types)<65536,"too many THR types")
                            ids[name]=len(types);types.append(name)
                        kind=ids[name]
                    try:
                        f32=struct.unpack("<f",struct.pack("<f",d))[0]
                    except OverflowError:
                        f32=0.0
                    if not math.isfinite(f32):f32=0.0
                    if f32!=d or math.copysign(1,f32)!=math.copysign(1,d):
                        require(len(exact)//16<MAX_ROWS,"too many exact lengths")
                        exact.extend(EXACT.pack(total,d))
                    raw.extend(NOTE.pack(t,f32,lane,kind))
                    counts[section]+=1;total+=1
                    canonical=[decimal(t),lane,decimal(d)]+([types[kind]] if kind else [])
                    expected.update(ghx.RECORD.pack(section,len(ghx.encode_json(canonical).encode())))
                    expected.update(ghx.encode_json(canonical).encode())
                    if len(raw)==per_file*16:flush()
                flush()
                sec=bytearray();start=0
                for section,n in zip(sections,counts):
                    require("sectionNotes" in section and set(section)<=SEC_KEYS,"unsupported THR section metadata")
                    flags=0
                    for field,value,present in FIELDS:
                        if field in section:
                            require(type(section[field]) is bool,"invalid THR section flag")
                            flags|=present|(value if section[field] else 0)
                    beats=bpm=0.0
                    if "sectionBeats" in section:flags|=256;beats=binary64(section["sectionBeats"])
                    if "bpm" in section:flags|=512;bpm=binary64(section["bpm"])
                    sec.extend(SECTION.pack(start,n&0xffffffff,flags,beats,bpm,n>>32,0));start+=n
                z.writestr("notes/sections.bin",table(b"TBLS",40,sec))
                if exact:z.writestr("notes/lengths.bin",table(b"TBLL",16,exact))
                meta={"song":song,"tbl":{"format":1,"minReader":1,"madeBy":"GHX",
                      "parts":[{"name":"normal","prefix":"","keyCount":keys,
                      "types":types,"noteCount":total,"noteFiles":file_no,"notesPerFile":per_file,
                      "sectionCount":len(sections),"extras":0,"exactLengths":len(exact)//16,
                      "playOrder":False}]}}
                z.writestr("chart-metadata.json",ghx.encode_json(meta).encode())
                if "events" in song:
                    z.writestr("chart-events.json",ghx.encode_json({"song":{"events":song["events"]}}).encode())
            actual=hashlib.sha256()
            with ThrReader(path,0,max_notes) as result:
                for section,note in result.records():
                    payload=ghx.encode_json(note).encode()
                    actual.update(ghx.RECORD.pack(section,len(payload))+payload)
                require(result.total==total and actual.digest()==expected.digest(),"THR roundtrip failed")
                require(result.chart=={"song":dict(song,notes=sections)},"THR metadata roundtrip failed")
            return total
        return publish(destination,write)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="command",required=True)
    for name in ("import","export"):
        q=sub.add_parser(name);q.add_argument("source");q.add_argument("destination")
        q.add_argument("--max-notes",type=int,default=ghx.DEFAULT_LIMIT)
        if name=="import":
            q.add_argument("--part",type=int,default=0);q.add_argument("--profile",choices=ghx.PROFILES,default="auto",help=argparse.SUPPRESS)
            q.add_argument("--block-size",type=int);q.add_argument("--indexed",action="store_true",default=None)
            q.add_argument("--compressed-manifest",action="store_true",default=None)
        else:
            q.add_argument("--notes-per-file",type=int,default=MAX_ROWS)
            q.add_argument("--method",choices=("store","deflate","lzma","zstd"),default="deflate")
    a=p.parse_args()
    try:
        n=(import_thr(a.source,a.destination,a.part,a.profile,a.block_size,a.indexed,a.max_notes,a.compressed_manifest)
           if a.command=="import" else export_thr(a.source,a.destination,a.notes_per_file,a.max_notes,
                                                   {"store":0,"deflate":8,"lzma":14,"zstd":93}[a.method]))
        print(json.dumps({"actual_notes":n,"valid":True}))
    except (ValueError,OSError,KeyError,TypeError,zipfile.BadZipFile,RuntimeError,zlib.error,lzma.LZMAError) as exc:
        p.exit(1,"THR conversion failed: "+str(exc)+"\n")


if __name__=="__main__":
    main()
