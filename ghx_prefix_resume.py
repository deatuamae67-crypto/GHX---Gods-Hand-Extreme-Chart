"""Indexed persistent physical prefix and row-log recovery for ordinary GHX.

Each GXSI chunk is an independent compression unit. In contrast with the
ordinary packer, initial compression windows never cross chunk boundaries.
"""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import stat
import struct
import tempfile
import ghx
import ghx_index
import ghx_paged as paged
import ghx_resume
import ghx_sections
import ghx_segment
import ghx_stage
import ghx_stage_index as si
import train_models
import validate_paged

require=ghx_stage.require
STATE_LIMIT=65536
LENGTH=struct.Struct("<I")

def sync(f):
    f.flush();os.fsync(f.fileno())

def sync_directory(path):
    if os.name!="nt":
        fd=os.open(path,os.O_RDONLY)
        try:os.fsync(fd)
        finally:os.close(fd)

def save_state(path,state):
    data=json.dumps(state,sort_keys=True,separators=(",",":")).encode("ascii")
    require(len(data)<=STATE_LIMIT,"checkpoint state exceeds limit")
    fd,name=tempfile.mkstemp(prefix=".state-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as f:f.write(data);sync(f)
        os.replace(name,path);sync_directory(path.parent)
    finally:
        if os.path.exists(name):os.unlink(name)

def load_state(path):
    require(stat.S_ISREG(path.lstat().st_mode),"state must be a regular file")
    with path.open("rb") as f:data=f.read(STATE_LIMIT+1)
    require(0<len(data)<=STATE_LIMIT,"invalid checkpoint state size")
    result=json.loads(data)
    require(type(result) is dict,"invalid checkpoint state")
    return result

def prefix_hash(f,descriptor):
    require(type(descriptor) is list and len(descriptor)==2 and type(descriptor[0]) is int
            and 0<=descriptor[0]<=f.seek(0,2),"invalid committed extent")
    n,digest=descriptor;f.seek(0);h=hashlib.sha256();left=n
    while left:
        data=ghx.exact_read(f,min(left,1<<20));h.update(data);left-=len(data)
    require(h.hexdigest()==digest,"committed prefix or index log hash mismatch")
    return h

def descriptor(f,h):return [f.tell(),h.hexdigest()]

def different(paths):
    for i,a in enumerate(paths):
        for b in paths[:i]:
            require(a.resolve()!=b.resolve(),"checkpoint paths must differ")
            if a.exists() and b.exists():require(not os.path.samefile(a,b),"aliased checkpoint paths")

def pack(source,stage,index,destination,workspace,profile="absolute",block_size=8<<20,
         page_rows=256,indexed=True,compact=True,section_rows=None,group_width=0,
         max_notes=ghx.DEFAULT_LIMIT,*,adaptive=False,stop_after_chunks=None):
    source,stage,index,dest,work=map(Path,(source,stage,index,destination,workspace))
    different([source,stage,index,dest,work])
    require(not dest.exists() and not dest.is_symlink(),"destination exists")
    require(type(adaptive) is bool and (stop_after_chunks is None or
            type(stop_after_chunks) is int and stop_after_chunks>=1),"invalid checkpoint policy")
    # Workspace is private to this operation and contains no input or output.
    for p in (source,stage,index,dest):
        require(work.resolve() not in p.resolve().parents,"input/output inside checkpoint workspace")
    config=ghx_resume.configuration(source,profile,block_size,page_rows,indexed,compact,section_rows,group_width,max_notes)
    config.update(prefix_schema=1,adaptive=adaptive,stage_sha256=train_models.fingerprint(stage).hex(),
                  index_sha256=train_models.fingerprint(index).hex(),partition="gxsi-chunks")
    compact=config["compact"];revision=8 if group_width else 6 if section_rows is not None else 4 if compact else 3
    header=ghx.HEADER.pack(b"GHX1",revision)
    work.mkdir(exist_ok=True)
    require(not work.is_symlink() and work.is_dir(),"workspace must be a regular directory")
    lock=work/"lock";lock.mkdir()
    try:
        state_path=work/"state.json";prefix_path=work/"prefix.bin";rows_path=work/"rows.bin"
        with si.Index(stage,index) as ix:
            require(ix.stage_hash.hex()==config["stage_sha256"] and
                    ghx_stage.HEADER.unpack(ix.binding[1])[1].hex()==config["source_sha256"] and
                    ix.binding[4]<=max_notes,"stage/index/source mismatch")
            def unchanged():
                for p,key in ((source,"source_sha256"),(stage,"stage_sha256"),(index,"index_sha256")):
                    require(train_models.fingerprint(p).hex()==config[key],"source, stage or index changed")
            if not state_path.exists():
                require(not state_path.is_symlink() and not prefix_path.exists() and not prefix_path.is_symlink()
                        and not rows_path.exists() and not rows_path.is_symlink(),"incomplete workspace initialization")
                ix.verify(source,max_notes)
                with prefix_path.open("xb") as f:f.write(header);sync(f)
                with rows_path.open("xb") as f:sync(f)
                state=dict(config=config,chunk=0,notes=0,blocks=0,
                           prefix=[len(header),hashlib.sha256(header).hexdigest()],
                           rows=[0,hashlib.sha256(b"").hexdigest()])
                save_state(state_path,state)
            else:state=load_state(state_path)
            require(state.get("config")==config,"checkpoint settings/source mismatch")
            chunk=state.get("chunk");notes=state.get("notes");blocks=state.get("blocks")
            require(all(type(x) is int for x in (chunk,notes,blocks)) and 0<=chunk<=ix.count and
                    0<=blocks<=notes<=ix.binding[4],"invalid checkpoint counters")
            require(notes==(ix.entry(chunk-1)[3] if chunk else 0),"checkpoint ordinal mismatch")
            for p in (prefix_path,rows_path):
                require(stat.S_ISREG(p.lstat().st_mode),"checkpoint data must be regular files")
            recovered=chunk;new=0
            with prefix_path.open("r+b") as prefix,rows_path.open("r+b") as log:
                ph=prefix_hash(prefix,state.get("prefix"));lh=prefix_hash(log,state.get("rows"))
                prefix.seek(0);require(ghx.exact_read(prefix,len(header))==header,"checkpoint GHX header mismatch")
                # Only discard bytes beyond a successfully verified commit.
                for f,key in ((prefix,"prefix"),(log,"rows")):
                    f.seek(state[key][0]);f.truncate();sync(f)
                cache=ghx_segment.WindowCache(lambda data:ghx.compress(data,profile),adaptive)
                while chunk<ix.count:
                    row=ix.entry(chunk);begin,end=row[2:4]
                    require(begin==notes,"checkpoint chunk order mismatch")
                    raw=bytearray();count=0
                    def flush():
                        nonlocal count,blocks
                        if not count:return
                        data=bytes(raw);parts=cache.choose(data,count)
                        ghx_resume.check_partition(data,count,parts)
                        for part,n,codec,packed in parts:
                            bounds=ghx_segment.bounds(part,ghx.decode_json,ghx_index.Bounds) if indexed else None
                            row_bytes=ghx.encode_json([prefix.tell(),bounds]).encode()
                            require(0<len(row_bytes)<=paged.PAGE_BYTES_MAX,"checkpoint index row exceeds budget")
                            log_bytes=LENGTH.pack(len(row_bytes))+row_bytes
                            frame=io.BytesIO()
                            paged.write_block(frame,codec,n,len(part),ghx.digest(part),packed,compact)
                            data=frame.getvalue()
                            prefix.write(data);ph.update(data);log.write(log_bytes);lh.update(log_bytes);blocks+=1
                        raw.clear();count=0
                    def emit(section,payload):
                        nonlocal count
                        record=ghx.RECORD.pack(section,len(payload))+payload
                        if raw and len(raw)+len(record)>block_size:flush()
                        raw.extend(record);count+=1
                    # Zero-note chunks are represented in the final metadata
                    # pass; no synthetic note is emitted for an empty section.
                    report=ix.records(begin,end,emit,max_notes=max_notes)
                    require(report["actual_notes"]==end-begin,"checkpoint chunk note mismatch")
                    flush();notes=end;chunk+=1;new+=1
                    sync(prefix);sync(log)
                    state=dict(config=config,chunk=chunk,notes=notes,blocks=blocks,
                               prefix=descriptor(prefix,ph),rows=descriptor(log,lh))
                    save_state(state_path,state)
                    if stop_after_chunks is not None and new>=stop_after_chunks:
                        unchanged()
                        return dict(paused=True,valid=False,recovered_chunks=recovered,new_chunks=new,
                                    committed_notes=notes,committed_blocks=blocks)
                require(notes==ix.binding[4],"incomplete indexed source")
                # Reuse physical frame bytes and exact saved index rows.
                # No existing window is recompressed or decoded at this point.
                with tempfile.TemporaryDirectory(prefix=".ghx-prefix-final-",dir=dest.parent) as tmp:
                    candidate=Path(tmp)/"candidate.ghx";expected=hashlib.sha256()
                    with candidate.open("wb") as out, \
                         tempfile.TemporaryFile(dir=tmp) as pages,tempfile.TemporaryFile(dir=tmp) as entries, \
                         tempfile.TemporaryFile(dir=tmp) as section_pages,tempfile.TemporaryFile(dir=tmp) as section_entries:
                        prefix.seek(0);shutil.copyfileobj(prefix,out,1<<20)
                        require(out.tell()==state["prefix"][0],"prefix copy extent mismatch")
                        spool=paged.PageSpool(pages,entries,page_rows,indexed,compact)
                        log.seek(0);previous=0
                        for _ in range(blocks):
                            n=LENGTH.unpack(ghx.exact_read(log,LENGTH.size))[0]
                            require(0<n<=paged.PAGE_BYTES_MAX and n<=state["rows"][0]-log.tell(),"invalid index row extent")
                            offset,bounds=ghx.decode_json(ghx.exact_read(log,n))
                            require(type(offset) is int and previous<offset<out.tell() and
                                    (previous!=0 or offset==len(header)),"invalid saved block offset")
                            require((indexed and type(bounds) is list and len(bounds)==3) or
                                    (not indexed and bounds is None),"invalid saved bounds")
                            spool.append(offset,bounds);previous=offset
                        require(log.tell()==state["rows"][0],"excess saved index rows")
                        sections=ghx_sections.SectionSpool(section_pages,section_entries,section_rows) if section_rows is not None else None
                        def record_digest(section,payload):
                            expected.update(ghx.RECORD.pack(section,len(payload)));expected.update(payload)
                        with ghx_stage.Stage(stage,bytes.fromhex(config["source_sha256"]),max_notes) as staged:
                            chart=staged.replay(record_digest,sections.append if sections is not None else None,check_notes=True)
                        spool.finish(out,chart,notes,sections,group_width);sync(out)
                    result=validate_paged.validate(candidate,max_notes)
                    require(result["actual_notes"]==notes and result["record_sha256"]==expected.hexdigest(),
                            "independent record digest mismatch")
                    with paged.PagedReader(candidate) as reader:
                        require(ghx.encode_json(reader.root_chart)==ghx.encode_json(chart),"root metadata mismatch")
                        if sections is not None:
                            require(result["section_page_sha256"]==sections.digest.hexdigest() and
                                    len(reader.sections)==sections.count,"section metadata mismatch")
                    unchanged();os.link(candidate,dest)
                return dict(result,paused=False,revision=revision,recovered_chunks=recovered,new_chunks=new,
                            committed_notes=notes,committed_blocks=blocks)
    finally:lock.rmdir()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("source","stage","index","destination","workspace"):p.add_argument(name)
    p.add_argument("--profile",choices=ghx.PROFILES,default="absolute")
    p.add_argument("--block-size",type=int,default=8<<20);p.add_argument("--page-rows",type=int,default=256)
    p.add_argument("--no-index",action="store_true");p.add_argument("--noncompact",action="store_true")
    p.add_argument("--section-rows",type=int);p.add_argument("--group-width",type=int,choices=(0,16,64,256),default=0)
    p.add_argument("--max-notes",type=int,default=ghx.DEFAULT_LIMIT)
    p.add_argument("--adaptive-blocks",action="store_true");p.add_argument("--stop-after-chunks",type=int)
    a=p.parse_args()
    try:
        print(json.dumps(pack(a.source,a.stage,a.index,a.destination,a.workspace,a.profile,a.block_size,a.page_rows,
                              not a.no_index,not a.noncompact,a.section_rows,a.group_width,a.max_notes,
                              adaptive=a.adaptive_blocks,stop_after_chunks=a.stop_after_chunks)));return 0
    except (ValueError,OSError,EOFError) as e:p.exit(1,"GHX prefix resume: "+str(e)+"\n")
if __name__=="__main__":raise SystemExit(main())
