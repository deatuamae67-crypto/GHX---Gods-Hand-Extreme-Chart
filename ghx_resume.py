"""Resumable fixed/adaptive-window compression of ordinary paged GHX (3/4/6/8).

Checkpoint files are not GHX archives. The source JSON is replayed to check
each recovered window byte for byte; only compression work is reused.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import struct
import tempfile
import ghx
import ghx_index
import ghx_paged as paged
import ghx_sections
import ghx_segment
import ghx_stage
from contextlib import nullcontext
import train_models
import validate_paged

MAGIC=b"GXRJ\x01\0\0\0"
MAGIC_ADAPTIVE=b"GXRJ\x02\0\0\0"
WINDOW=struct.Struct("<QII32s")
FRAME=struct.Struct("<BIII32s32s") # codec, count, raw, stored, raw hash, stored hash
CONFIG_LIMIT=16384

def require(ok,msg):
    if not ok:raise ValueError(msg)

def plain_file(path):
    require(stat.S_ISREG(path.lstat().st_mode),"checkpoint must be a regular file")

def configuration(source,profile,block_size,page_rows,indexed,compact,section_rows,group_width,max_notes):
    require(profile in ghx.PROFILES and type(block_size) is int and 1<=block_size<=ghx.MAX_BLOCK,"invalid compression settings")
    require(type(page_rows) is int and 1<=page_rows<=4096 and type(indexed) is bool and type(compact) is bool,"invalid layout")
    require(section_rows is None or type(section_rows) is int and 1<=section_rows<=4096,"invalid section rows")
    require(type(group_width) is int and group_width in (0,16,64,256),"invalid group width")
    require(type(max_notes) is int and 0<=max_notes<2**64,"invalid note budget")
    compact=compact or section_rows is not None or bool(group_width)
    return dict(schema=1,source_sha256=train_models.fingerprint(source).hex(),profile=profile,block_size=block_size,
                page_rows=page_rows,indexed=indexed,compact=compact,section_rows=section_rows,
                group_width=group_width,max_notes=max_notes)

def config_bytes(config):
    data=json.dumps(config,sort_keys=True,separators=(",",":")).encode("ascii")
    require(0<len(data)<=CONFIG_LIMIT,"invalid checkpoint configuration size")
    return (MAGIC_ADAPTIVE if config["schema"]==2 else MAGIC)+struct.pack("<I",len(data))+data+ghx.digest(data)

class Journal:
    def __init__(self,path,config):
        self.path=path;self.head=config_bytes(config)
        # Exclusive create, or existing regular file. Do not follow symlinks.
        if path.exists() or path.is_symlink():
            plain_file(path);self.f=path.open("r+b")
            try:require(ghx.exact_read(self.f,len(self.head))==self.head,"checkpoint settings/source mismatch")
            except BaseException:self.f.close();raise
        else:
            self.f=path.open("x+b")
            try:self.f.write(self.head);self.sync()
            except BaseException:self.f.close();raise
        self.original_end=self.f.seek(0,2);self.f.seek(len(self.head))
        self.reused=0;self.new=0;self.repaired=False
    def __enter__(self):return self
    def __exit__(self,*args):self.f.close()
    def sync(self):self.f.flush();os.fsync(self.f.fileno())
    def recover(self,raw,count):
        f=self.f;start=f.tell();left=self.original_end-start
        if left<=0:return None
        # A partial final frame may result from an interrupted append.
        if left<FRAME.size:
            self.truncate_tail(start);return None
        codec,n,size,stored,digest,packed_digest=FRAME.unpack(ghx.exact_read(f,FRAME.size))
        require(codec in (*range(27),30,35,40) and 0<n<=size//8 and 0<size<=ghx.MAX_BLOCK and 0<stored<=ghx.MAX_BLOCK,
                "invalid checkpoint frame")
        if left<FRAME.size+stored:
            self.truncate_tail(start);return None
        packed=ghx.exact_read(f,stored)
        require(ghx.digest(packed)==packed_digest,"checkpoint compressed hash mismatch")
        require(n==count and size==len(raw) and ghx.digest(raw)==digest,"checkpoint/source record mismatch")
        require(ghx.decompress(codec,packed,size)==raw,"checkpoint decoded bytes differ from source")
        self.reused+=1;return codec,packed
    def truncate_tail(self,start):
        self.f.seek(start);self.f.truncate();self.sync()
        self.original_end=start;self.repaired=True
    def append(self,raw,count,codec,packed):
        require(self.f.tell()>=self.original_end,"checkpoint has unconsumed frames")
        self.f.write(FRAME.pack(codec,count,len(raw),len(packed),ghx.digest(raw),ghx.digest(packed)))
        self.f.write(packed);self.sync();self.new+=1
    def finish(self):
        require(self.f.tell()>=self.original_end,"checkpoint contains excess records")

def check_partition(raw,count,parts):
    require(1<=len(parts)<=4,"invalid adaptive partition")
    offset=rows=0
    for part,n,codec,packed in parts:
        require(codec in (*range(27),30,35,40) and 0<len(packed)<=len(part)<=ghx.MAX_BLOCK
                and 0<n<=count-rows and part==raw[offset:offset+len(part)],"invalid checkpoint partition")
        require(ghx.decompress(codec,packed,len(part))==part,"checkpoint decoded bytes differ from source")
        pos=found=0
        while pos<len(part):
            require(len(part)-pos>=ghx.RECORD.size,"partition cuts a record")
            _,length=ghx.RECORD.unpack_from(part,pos);pos+=ghx.RECORD.size
            require(0<length<=ghx.MAX_NOTE and length<=len(part)-pos,"partition cuts a record")
            pos+=length;found+=1
        require(found==n,"partition record count mismatch")
        offset+=len(part);rows+=n
    require(offset==len(raw) and rows==count,"partition coverage mismatch")

class AdaptiveJournal(Journal):
    """Version 2: one durable transaction per original input window."""
    def recover(self,raw,count):
        f=self.f;start=f.tell();left=self.original_end-start
        if left<=0:return None
        if left<WINDOW.size:
            self.truncate_tail(start);return None
        n,size,number,digest=WINDOW.unpack(ghx.exact_read(f,WINDOW.size))
        require(n==count and size==len(raw) and 1<=number<=4 and digest==ghx.digest(raw),
                "checkpoint window/source mismatch")
        parts=[];offset=rows=0
        for _ in range(number):
            if self.original_end-f.tell()<FRAME.size:
                self.truncate_tail(start);return None
            codec,n,size,stored,digest,packed_digest=FRAME.unpack(ghx.exact_read(f,FRAME.size))
            require(codec in (*range(27),30,35,40) and 0<n<=min(size//8,count-rows)
                    and 0<stored<=size<=len(raw)-offset,"invalid checkpoint partition extent")
            if self.original_end-f.tell()<stored:
                self.truncate_tail(start);return None
            packed=ghx.exact_read(f,stored);part=raw[offset:offset+size]
            require(ghx.digest(packed)==packed_digest and ghx.digest(part)==digest,"checkpoint frame hash mismatch")
            parts.append((part,n,codec,packed));offset+=size;rows+=n
        check_partition(raw,count,parts)
        self.reused+=1;return tuple(parts)
    def append(self,raw,count,parts):
        require(self.f.tell()>=self.original_end,"checkpoint has unconsumed windows")
        check_partition(raw,count,parts)
        self.f.write(WINDOW.pack(count,len(raw),len(parts),ghx.digest(raw)))
        for part,n,codec,packed in parts:
            self.f.write(FRAME.pack(codec,n,len(part),len(packed),ghx.digest(part),ghx.digest(packed)))
            self.f.write(packed)
        self.sync();self.new+=1

def pack(source,destination,checkpoint,profile="absolute",block_size=8<<20,page_rows=256,indexed=True,
         compact=True,section_rows=None,group_width=0,max_notes=ghx.DEFAULT_LIMIT,*,stop_after=None,adaptive=False,stage=None):
    """Return a verified archive report, or a paused report for explicit test/CLI limit."""
    source=Path(source);dest=Path(destination);journal=Path(checkpoint)
    for a,b in ((source,dest),(source,journal),(dest,journal)):
        require(a.resolve()!=b.resolve(),"source, destination and checkpoint must differ")
        if a.exists() and b.exists():require(not os.path.samefile(a,b),"aliased checkpoint path")
    require(not dest.exists() and not dest.is_symlink(),"destination exists")
    require(stop_after is None or type(stop_after) is int and stop_after>=1,"invalid pause threshold")
    config=configuration(source,profile,block_size,page_rows,indexed,compact,section_rows,group_width,max_notes)
    require(type(adaptive) is bool,"invalid adaptive policy")
    if adaptive:config.update(schema=2,adaptive=True)
    compact=config["compact"];revision=8 if group_width else 6 if section_rows is not None else 4 if compact else 3
    if stage is not None:
        stage=Path(stage)
        for path in (source,dest,journal):
            require(stage.resolve()!=path.resolve() and (not path.exists() or not os.path.samefile(stage,path)),"stage path collision")
    lock=journal.with_name(journal.name+".lock")
    # Conservative ownership: a killed process leaves a lock. Operator must
    # establish that no process uses the journal before removing the stale lock.
    require(lock.resolve()!=dest.resolve() and lock.resolve()!=source.resolve() and (stage is None or lock.resolve()!=stage.resolve()),"checkpoint lock path collision")
    with lock.open("x",encoding="ascii") as owner:
        owner.write(str(os.getpid())+"\n");owner.flush();os.fsync(owner.fileno())
    class Pause(Exception):pass
    try:
        with (ghx_stage.Stage(stage,bytes.fromhex(config["source_sha256"]),max_notes) if stage is not None else nullcontext()) as staged, \
             (AdaptiveJournal if adaptive else Journal)(journal,config) as saved,tempfile.TemporaryDirectory(prefix=".ghx-resume-",dir=dest.parent) as tmp:
            candidate=Path(tmp)/"candidate.ghx"
            expected=hashlib.sha256();raw=bytearray();count=total=0
            bounds=ghx_index.Bounds()
            cache=ghx_segment.WindowCache(lambda data:ghx.compress(data,profile),adaptive)
            try:
                with (source.open(encoding="utf-8") if staged is None else nullcontext()) as src,candidate.open("wb") as out, \
                     tempfile.TemporaryFile(dir=tmp) as pages,tempfile.TemporaryFile(dir=tmp) as entries, \
                     tempfile.TemporaryFile(dir=tmp) as section_pages,tempfile.TemporaryFile(dir=tmp) as section_entries:
                    spool=paged.PageSpool(pages,entries,page_rows,indexed,compact)
                    sections=ghx_sections.SectionSpool(section_pages,section_entries,section_rows) if section_rows is not None else None
                    out.write(ghx.HEADER.pack(b"GHX1",revision))
                    def flush():
                        nonlocal count,bounds
                        if not count:return
                        data=bytes(raw);item=saved.recover(data,count)
                        if adaptive:
                            if item is None:
                                parts=cache.choose(data,count)
                                saved.append(data,count,parts)
                            else:parts=item
                        else:
                            if item is None:
                                _,_,codec,packed=cache.choose(data,count)[0]
                                require(ghx.decompress(codec,packed,len(data))==data,"new compression inverse mismatch")
                                saved.append(data,count,codec,packed)
                            else:codec,packed=item
                            parts=((data,count,codec,packed),)
                        for part,rows,codec,packed in parts:
                            entry=(bounds.values() if len(parts)==1 else ghx_segment.bounds(part,ghx.decode_json,ghx_index.Bounds)) if indexed else None
                            spool.append(out.tell(),entry)
                            paged.write_block(out,codec,rows,len(part),ghx.digest(part),packed,compact)
                        raw.clear();count=0;bounds=ghx_index.Bounds()
                        if stop_after is not None and saved.new>=stop_after:raise Pause()
                    def emit_raw(section,payload,note=None):
                        nonlocal count,total
                        require(total<max_notes,"note budget exceeded")
                        require(0<len(payload)<=ghx.MAX_NOTE and 0<=section<2**32,"note or section exceeds limit")
                        record=ghx.RECORD.pack(section,len(payload))+payload
                        if raw and len(raw)+len(record)>block_size:flush()
                        if indexed:bounds.add(ghx.decode_json(payload) if note is None else note)
                        raw.extend(record);expected.update(record);count+=1;total+=1
                    def emit(section,note):emit_raw(section,ghx.encode_json(note).encode("utf-8"),note)
                    callback=sections.append if sections is not None else None
                    chart=staged.replay(emit_raw,callback) if staged is not None else ghx.parse_chart(src,emit,callback)
                    flush()
                    saved.finish();spool.finish(out,chart,total,sections,group_width)
                    out.flush();os.fsync(out.fileno())
                report=validate_paged.validate(candidate,max_notes)
                require(report["actual_notes"]==total and report["record_sha256"]==expected.hexdigest(),"independent record digest mismatch")
                with paged.PagedReader(candidate) as reader:
                    require(ghx.encode_json(reader.root_chart)==ghx.encode_json(chart),"root metadata mismatch")
                    if sections is not None:
                        require(report["section_page_sha256"]==sections.digest.hexdigest() and len(reader.sections)==sections.count,"section metadata mismatch")
                require(train_models.fingerprint(source).hex()==config["source_sha256"],"source changed during compression")
                os.link(candidate,dest)
                return dict(report,revision=revision,reused_blocks=saved.reused,new_blocks=saved.new,repaired_tail=saved.repaired,paused=False,staged=staged is not None)
            except Pause:
                require(train_models.fingerprint(source).hex()==config["source_sha256"],"source changed during compression")
                return dict(paused=True,valid=False,reused_blocks=saved.reused,new_blocks=saved.new,repaired_tail=saved.repaired,staged=staged is not None)
    finally:
        lock.unlink()

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source");parser.add_argument("destination");parser.add_argument("checkpoint")
    parser.add_argument("--profile",choices=ghx.PROFILES,default="absolute")
    parser.add_argument("--block-size",type=int,default=8<<20);parser.add_argument("--page-rows",type=int,default=256)
    parser.add_argument("--no-index",action="store_true");parser.add_argument("--noncompact",action="store_true")
    parser.add_argument("--section-rows",type=int);parser.add_argument("--group-width",type=int,choices=(0,16,64,256),default=0)
    parser.add_argument("--max-notes",type=int,default=ghx.DEFAULT_LIMIT)
    parser.add_argument("--adaptive-blocks",action="store_true")
    parser.add_argument("--stage",help="reuse a verified source-bound explicit-record stage")
    parser.add_argument("--stop-after-blocks",type=int,help="pause after this many newly committed input windows")
    a=parser.parse_args()
    try:
        print(json.dumps(pack(a.source,a.destination,a.checkpoint,a.profile,a.block_size,a.page_rows,not a.no_index,
                              not a.noncompact,a.section_rows,a.group_width,a.max_notes,stop_after=a.stop_after_blocks,adaptive=a.adaptive_blocks,stage=a.stage)))
        return 0
    except (ValueError,OSError,EOFError) as e:parser.exit(1,"GHX resume: "+str(e)+"\n")
if __name__=="__main__":raise SystemExit(main())
