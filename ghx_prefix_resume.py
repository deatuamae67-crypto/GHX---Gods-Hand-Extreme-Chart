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
from contextlib import ExitStack
import shutil
import stat
import subprocess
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

# V2 retains fully compressed page spools; incomplete pages are restored
# from the last bounded set of ordinary row-log entries.
PAGE_FILES=("block_pages","block_entries","section_pages","section_entries","section_log")

class AppendStream:
    def __init__(self,f,desc):
        self.f=f;self.hash=prefix_hash(f,desc);self.length=desc[0]
    def __getattr__(self,name):return getattr(self.f,name)
    def write(self,data):
        require(self.f.tell()==self.length,"nonappend checkpoint page write")
        n=self.f.write(data);require(n==len(data),"short checkpoint page write")
        self.hash.update(data);self.length+=n;return n
    def commit(self):
        require(self.f.tell()==self.length,"checkpoint page cursor mismatch")
        sync(self.f);return [self.length,self.hash.hexdigest()]

def logged_value(f,end,limit):
    require(f.tell()<=end-LENGTH.size,"truncated saved row")
    n=LENGTH.unpack(ghx.exact_read(f,LENGTH.size))[0]
    require(0<n<=limit and n<=end-f.tell(),"invalid saved row extent")
    return ghx.decode_json(ghx.exact_read(f,n))

class SectionDigest:
    """Independent expected section-page digest; never compresses metadata."""
    def __init__(self,rows):
        self.rows=rows;self.count=0;self.pending=[];self.pending_bytes=2;self.digest=hashlib.sha256()
    def append(self,index,value):
        require(index==self.count,"section order mismatch")
        data=ghx.encode_json(value).encode()
        extra=len(data)+bool(self.pending)
        require(self.pending_bytes+extra<=ghx_sections.MAX_PAGE,"section page exceeds budget")
        self.pending.append(data);self.pending_bytes+=extra;self.count+=1
        if len(self.pending)==self.rows:self.flush()
    def flush(self):
        if not self.pending:return
        raw=b"["+b",".join(self.pending)+b"]"
        self.digest.update(struct.pack("<Q",len(raw)));self.digest.update(raw)
        self.pending.clear();self.pending_bytes=2

class PersistentPages:
    def __init__(self,stack,work,state,log,config,section_count):
        self.streams={}
        meta=state.get("pages")
        require(type(meta) is dict and meta.get("sections")==section_count,"invalid page checkpoint state")
        self.block_pending=meta.get("block_pending");self.section_pending=meta.get("section_pending")
        require(type(self.block_pending) is int and 0<=self.block_pending<=state["rows"][0],"invalid pending block rows")
        descs=meta.get("files")
        require(type(descs) is dict and set(descs)==set(PAGE_FILES),"invalid checkpoint page descriptors")
        for key in PAGE_FILES:
            path=work/(key+".bin")
            require(stat.S_ISREG(path.lstat().st_mode),"checkpoint page data must be regular files")
            f=stack.enter_context(path.open("r+b"))
            self.streams[key]=AppendStream(f,descs[key])
        # Every committed page/log stream is verified before discarding tails.
        for f in self.streams.values():
            f.seek(f.length);f.truncate();sync(f.f)
        s=self.streams
        self.spool=paged.PageSpool(s["block_pages"],s["block_entries"],config["page_rows"],config["indexed"],config["compact"])
        blocks=state["blocks"];pending=blocks%config["page_rows"]
        require(s["block_entries"].length==(blocks-pending)//config["page_rows"]*paged.ENTRY.size,"invalid completed page count")
        self.spool.blocks=blocks-pending
        log.seek(self.block_pending)
        previous=0
        for _ in range(pending):
            offset,bounds=logged_value(log,state["rows"][0],paged.PAGE_BYTES_MAX)
            require(type(offset) is int and previous<offset<state["prefix"][0],"invalid pending block offset")
            self.spool.append(offset,bounds);previous=offset
        require(log.tell()==state["rows"][0],"pending block row extent mismatch")
        self.sections=None
        rows=config["section_rows"];sl=s["section_log"]
        require(type(self.section_pending) is int and 0<=self.section_pending<=sl.length,"invalid pending sections")
        if rows is not None:
            self.sections=ghx_sections.SectionSpool(s["section_pages"],s["section_entries"],rows)
            pending=section_count%rows
            require(s["section_entries"].length==(section_count-pending)//rows*ghx_sections.ENTRY.size,"invalid completed section page count")
            self.sections.count=section_count-pending
            sl.seek(self.section_pending)
            for _ in range(pending):
                value=logged_value(sl,sl.length,ghx_sections.MAX_PAGE)
                self.sections.append(self.sections.count,value)
            require(sl.tell()==sl.length,"pending section row extent mismatch")
        else:
            require(all(s[k].length==0 for k in ("section_pages","section_entries","section_log")) and self.section_pending==0,
                    "unexpected section page state")
    def append_block(self,offset,bounds,log_end):
        self.spool.append(offset,bounds)
        if not self.spool.pending:self.block_pending=log_end
    def append_section(self,ordinal,payload):
        if self.sections is None:return
        sl=self.streams["section_log"];sl.write(LENGTH.pack(len(payload))+payload)
        self.sections.append(ordinal,ghx.decode_json(payload))
        if not self.sections.pending:self.section_pending=sl.tell()
    def commit(self,section_count):
        require(self.sections is None or self.sections.count==section_count,"checkpoint section count mismatch")
        return dict(sections=section_count,block_pending=self.block_pending,section_pending=self.section_pending,
                    files={key:f.commit() for key,f in self.streams.items()})

NATIVE_PROFILES=("auto","rapid","fast","balanced","max","v11-absolute","v12-absolute","v13-absolute",
                 "v14-absolute","v20-absolute","v21-absolute","v22-absolute","v23-absolute",
                 "v25-absolute","v26-absolute","v38-absolute","absolute")

PIPE_MAGIC=b"GXPS\x01\0\0\0"
PIPE_REQUEST=struct.Struct("<4sQQ")
PIPE_FRAME=struct.Struct("<II")
PIPE_DONE=struct.Struct("<QQQ")
PIPE_LIMIT=ghx.MAX_BLOCK+ghx.MAX_NOTE+13

def native_options(config,workers,limit):
    args=["--profile",config["profile"],"--workers",str(workers),"--block-size",str(config["block_size"]),
          "--max-notes",str(limit)]
    if config["indexed"]:args.append("--indexed")
    if config["compact"]:args.append("--compact-blocks")
    if config["adaptive"]:args.append("--adaptive-blocks")
    return args

class NativeSession:
    """Lazy half-duplex binary session, one child for all new nonempty chunks."""
    def __init__(self,binary,workers,config):
        self.binary=binary;self.workers=workers;self.config=config
        self.proc=None;self.stderr=None;self.starts=0
    def __enter__(self):return self
    def __exit__(self,typ,value,tb):
        if self.proc is None:return
        try:
            if typ is not None and self.proc.poll() is None:self.proc.kill()
            try:self.proc.stdin.close()
            except (BrokenPipeError,OSError):pass
            try:status=self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill();self.proc.wait()
                if typ is None:raise ValueError("native session failed to exit")
            else:
                if typ is None and status!=0:raise ValueError("native session exit failed: "+self.error())
        finally:
            self.proc.stdout.close();self.stderr.close()
    def error(self):
        if self.stderr is None:return ""
        self.stderr.seek(0);return self.stderr.read(512).decode(errors="replace")
    def start(self):
        if self.proc is not None:return
        self.stderr=tempfile.TemporaryFile()
        try:
            self.proc=subprocess.Popen([str(self.binary),"serve-prefix-chunks",*native_options(self.config,self.workers,self.config["max_notes"])],
                                       stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=self.stderr)
        except BaseException:self.stderr.close();self.stderr=None;raise
        self.starts+=1
        require(ghx.exact_read(self.proc.stdout,len(PIPE_MAGIC))==PIPE_MAGIC,"native session protocol mismatch")
    def encode(self,raw,expected,append_frame):
        require(0<len(raw)<=PIPE_LIMIT and 0<expected<=len(raw)//8,"native request exceeds bounds")
        self.start();p=self.proc
        try:
            p.stdin.write(PIPE_REQUEST.pack(b"GXPC",len(raw),expected))
            p.stdin.write(raw);p.stdin.flush()
            offset=blocks=0
            while True:
                tag=ghx.exact_read(p.stdout,1)
                if tag==b"D":
                    notes,n,size=PIPE_DONE.unpack(ghx.exact_read(p.stdout,PIPE_DONE.size))
                    require(notes==expected and n==blocks and size==offset and 0<blocks<=expected,"invalid native terminal report")
                    return
                require(tag==b"F" and blocks<expected,"invalid native response tag or count")
                row_len,frame_len=PIPE_FRAME.unpack(ghx.exact_read(p.stdout,PIPE_FRAME.size))
                require(0<row_len<=paged.PAGE_BYTES_MAX and 32<frame_len<=ghx.MAX_BLOCK+52,
                        "invalid native response extent")
                at,bounds=ghx.decode_json(ghx.exact_read(p.stdout,row_len))
                require(type(at) is int and at==offset,"native response offset mismatch")
                require((self.config["indexed"] and type(bounds) is list and len(bounds)==3) or
                        (not self.config["indexed"] and bounds is None),"invalid native response bounds")
                data=ghx.exact_read(p.stdout,frame_len)
                append_frame(data,bounds);offset+=frame_len;blocks+=1
        except (BrokenPipeError,EOFError) as e:
            raise ValueError("native session interrupted: "+self.error()) from e

def native_chunk(binary,workers,ix,chunk,config,section_visitor,append_frame,work,session=None):
    """Run one native encoder invocation per indexed chunk, not per note."""
    row=ix.entry(chunk);expected=row[3]-row[2]
    if session is not None:
        raw=bytearray()
        def emit(section,payload):
            require(len(raw)+8+len(payload)<=PIPE_LIMIT,"native chunk request exceeds bounds")
            raw.extend(ghx.RECORD.pack(section,len(payload)));raw.extend(payload)
        report=ix.visit_chunk(chunk,emit,section_visitor)
        require(report["actual_notes"]==expected,"native chunk source count mismatch")
        if expected:session.encode(raw,expected,append_frame)
        return report
    with tempfile.TemporaryDirectory(prefix=".native-chunk-",dir=work) as tmp:
        tmp=Path(tmp);source=tmp/"records";frames=tmp/"frames";rows=tmp/"rows"
        with source.open("wb") as out:
            def emit(section,payload):out.write(ghx.RECORD.pack(section,len(payload))+payload)
            report=ix.visit_chunk(chunk,emit,section_visitor)
        require(report["actual_notes"]==expected,"native chunk source count mismatch")
        if not expected:return report
        args=[str(binary),"encode-prefix-chunk",str(source),str(frames),str(rows),*native_options(config,workers,expected)]
        result=subprocess.run(args,capture_output=True,check=False)
        require(result.returncode==0,"native chunk compression failed: "+result.stderr[:512].decode(errors="replace"))
        meta=json.loads(result.stdout)
        size=frames.stat().st_size;log_size=rows.stat().st_size
        require(meta.get("valid") is True and meta.get("actual_notes")==expected and meta.get("bytes")==size and
                type(meta.get("blocks")) is int and 0<meta["blocks"]<=expected,"invalid native chunk report")
        with frames.open("rb") as f,rows.open("rb") as log:
            offset,bounds=logged_value(log,log_size,paged.PAGE_BYTES_MAX)
            require(type(offset) is int and offset==0,"invalid native initial offset")
            for i in range(meta["blocks"]):
                if i+1<meta["blocks"]:
                    next_offset,next_bounds=logged_value(log,log_size,paged.PAGE_BYTES_MAX)
                else:next_offset,next_bounds=size,None
                require(type(next_offset) is int and offset<next_offset<=size and
                        next_offset-offset<=ghx.MAX_BLOCK+52,"invalid native frame extent")
                require((config["indexed"] and type(bounds) is list and len(bounds)==3) or
                        (not config["indexed"] and bounds is None),"invalid native block bounds")
                data=ghx.exact_read(f,next_offset-offset)
                append_frame(data,bounds);offset,bounds=next_offset,next_bounds
            require(f.tell()==size and log.tell()==log_size,"native chunk output extent mismatch")
        return report

def pack(source,stage,index,destination,workspace,profile="absolute",block_size=8<<20,
         page_rows=256,indexed=True,compact=True,section_rows=None,group_width=0,
         max_notes=ghx.DEFAULT_LIMIT,*,adaptive=False,stop_after_chunks=None,persist_pages=False,native_encoder=None,workers=1,native_transport="pipe"):
    source,stage,index,dest,work=map(Path,(source,stage,index,destination,workspace))
    require(type(workers) is int and 1<=workers<=4,"invalid worker count")
    require(native_transport in ("pipe","files"),"invalid native transport")
    if native_encoder is not None:
        native_encoder=Path(native_encoder).resolve()
        require(native_encoder.is_file() and profile in NATIVE_PROFILES,"invalid native encoder or profile")
        require(work.resolve() not in native_encoder.parents,"native encoder inside workspace")
        different([source,stage,index,dest,work,native_encoder])
    else:
        require(workers==1,"parallel workers require native encoder")
        different([source,stage,index,dest,work])
    require(not dest.exists() and not dest.is_symlink(),"destination exists")
    require(type(persist_pages) is bool and type(adaptive) is bool and (stop_after_chunks is None or
            type(stop_after_chunks) is int and stop_after_chunks>=1),"invalid checkpoint policy")
    # Workspace is private to this operation and contains no input or output.
    for p in (source,stage,index,dest):
        require(work.resolve() not in p.resolve().parents,"input/output inside checkpoint workspace")
    config=ghx_resume.configuration(source,profile,block_size,page_rows,indexed,compact,section_rows,group_width,max_notes)
    config.update(prefix_schema=2 if persist_pages else 1,adaptive=adaptive,stage_sha256=train_models.fingerprint(stage).hex(),
                  index_sha256=train_models.fingerprint(index).hex(),partition="gxsi-chunks")
    if native_encoder is not None:
        config.update(encoder="native-prefix-v1",encoder_sha256=train_models.fingerprint(native_encoder).hex())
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
                if native_encoder is not None:require(train_models.fingerprint(native_encoder).hex()==config["encoder_sha256"],"native encoder changed")
            if not state_path.exists():
                require(not state_path.is_symlink() and not prefix_path.exists() and not prefix_path.is_symlink()
                        and not rows_path.exists() and not rows_path.is_symlink(),"incomplete workspace initialization")
                ix.verify(source,max_notes)
                with prefix_path.open("xb") as f:f.write(header);sync(f)
                with rows_path.open("xb") as f:sync(f)
                state=dict(config=config,chunk=0,notes=0,blocks=0,
                           prefix=[len(header),hashlib.sha256(header).hexdigest()],
                           rows=[0,hashlib.sha256(b"").hexdigest()])
                if persist_pages:
                    for key in PAGE_FILES:
                        with (work/(key+".bin")).open("xb") as f:sync(f)
                    state["pages"]=dict(sections=0,block_pending=0,section_pending=0,
                                        files={k:[0,hashlib.sha256(b"").hexdigest()] for k in PAGE_FILES})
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
            with prefix_path.open("r+b") as prefix,rows_path.open("r+b") as log,ExitStack() as stack:
                ph=prefix_hash(prefix,state.get("prefix"));lh=prefix_hash(log,state.get("rows"))
                prefix.seek(0);require(ghx.exact_read(prefix,len(header))==header,"checkpoint GHX header mismatch")
                # Only discard bytes beyond a successfully verified commit.
                for f,key in ((prefix,"prefix"),(log,"rows")):
                    f.seek(state[key][0]);f.truncate();sync(f)
                section_count=ix.entry(chunk-1)[5] if chunk else 0
                durable=PersistentPages(stack,work,state,log,config,section_count) if persist_pages else None
                session=stack.enter_context(NativeSession(native_encoder,workers,config)) if native_encoder is not None and native_transport=="pipe" else None
                cache=ghx_segment.WindowCache(lambda data:ghx.compress(data,profile),adaptive)
                while chunk<ix.count:
                    row=ix.entry(chunk);begin,end=row[2:4]
                    require(begin==notes,"checkpoint chunk order mismatch")
                    raw=bytearray();count=0
                    def append_frame(data,bounds):
                        nonlocal blocks
                        offset=prefix.tell();row_bytes=ghx.encode_json([offset,bounds]).encode()
                        require(0<len(row_bytes)<=paged.PAGE_BYTES_MAX,"checkpoint index row exceeds budget")
                        log_bytes=LENGTH.pack(len(row_bytes))+row_bytes
                        prefix.write(data);ph.update(data);log.write(log_bytes);lh.update(log_bytes);blocks+=1
                        if durable is not None:durable.append_block(offset,bounds,log.tell())
                    def flush():
                        nonlocal count,blocks
                        if not count:return
                        data=bytes(raw);parts=cache.choose(data,count)
                        ghx_resume.check_partition(data,count,parts)
                        for part,n,codec,packed in parts:
                            bounds=ghx_segment.bounds(part,ghx.decode_json,ghx_index.Bounds) if indexed else None
                            frame=io.BytesIO()
                            paged.write_block(frame,codec,n,len(part),ghx.digest(part),packed,compact)
                            append_frame(frame.getvalue(),bounds)
                        raw.clear();count=0
                    def emit(section,payload):
                        nonlocal count
                        record=ghx.RECORD.pack(section,len(payload))+payload
                        if raw and len(raw)+len(record)>block_size:flush()
                        raw.extend(record);count+=1
                    # Zero-note chunks are represented in the final metadata
                    # pass; no synthetic note is emitted for an empty section.
                    if native_encoder is not None:
                        report=native_chunk(native_encoder,workers,ix,chunk,config,
                                            durable.append_section if durable is not None else lambda *_:None,append_frame,work,session)
                        section_count=row[5]
                    elif durable is not None:
                        report=ix.visit_chunk(chunk,emit,durable.append_section)
                        section_count=row[5]
                    else:report=ix.records(begin,end,emit,max_notes=max_notes)
                    require(report["actual_notes"]==end-begin,"checkpoint chunk note mismatch")
                    flush();notes=end;chunk+=1;new+=1
                    sync(prefix);sync(log)
                    state=dict(config=config,chunk=chunk,notes=notes,blocks=blocks,
                               prefix=descriptor(prefix,ph),rows=descriptor(log,lh))
                    if durable is not None:state["pages"]=durable.commit(section_count)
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
                        if durable is not None:
                            spool=durable.spool;sections=durable.sections
                            require(spool.blocks==blocks and (sections is None or sections.count==ix.binding[5]),"final spool count mismatch")
                            metadata_expected=SectionDigest(section_rows) if sections is not None else None
                        else:
                            spool=paged.PageSpool(pages,entries,page_rows,indexed,compact)
                            log.seek(0);previous=0
                            for _ in range(blocks):
                                offset,bounds=logged_value(log,state["rows"][0],paged.PAGE_BYTES_MAX)
                                require(type(offset) is int and previous<offset<out.tell() and
                                        (previous!=0 or offset==len(header)),"invalid saved block offset")
                                require((indexed and type(bounds) is list and len(bounds)==3) or
                                        (not indexed and bounds is None),"invalid saved bounds")
                                spool.append(offset,bounds);previous=offset
                            require(log.tell()==state["rows"][0],"excess saved index rows")
                            sections=ghx_sections.SectionSpool(section_pages,section_entries,section_rows) if section_rows is not None else None
                            metadata_expected=sections
                        def record_digest(section,payload):
                            expected.update(ghx.RECORD.pack(section,len(payload)));expected.update(payload)
                        # All replay outputs are private and disposable. Fuse
                        # event authentication, full-stage hash and expected
                        # ordered-record digest in one final scan.
                        with ghx_stage.Stage(stage,bytes.fromhex(config["source_sha256"]),max_notes,
                                             defer_event_verification=True) as staged:
                            chart=staged.replay(record_digest,metadata_expected.append if metadata_expected is not None else None,
                                                check_notes=True,expected_stage_sha256=bytes.fromhex(config["stage_sha256"]))
                        if durable is not None and metadata_expected is not None:metadata_expected.flush()
                        spool.finish(out,chart,notes,sections,group_width);sync(out)
                    result=validate_paged.validate(candidate,max_notes)
                    require(result["actual_notes"]==notes and result["record_sha256"]==expected.hexdigest(),
                            "independent record digest mismatch")
                    with paged.PagedReader(candidate) as reader:
                        require(ghx.encode_json(reader.root_chart)==ghx.encode_json(chart),"root metadata mismatch")
                        if sections is not None:
                            require(result["section_page_sha256"]==metadata_expected.digest.hexdigest() and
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
    p.add_argument("--persist-pages",action="store_true",help="retain completed compressed index and section pages in a v2 workspace")
    p.add_argument("--native-encoder",help="path to native GHX executable for parallel chunk encoding")
    p.add_argument("--workers",type=int,default=1)
    p.add_argument("--native-transport",choices=("pipe","files"),default="pipe")
    a=p.parse_args()
    try:
        print(json.dumps(pack(a.source,a.stage,a.index,a.destination,a.workspace,a.profile,a.block_size,a.page_rows,
                              not a.no_index,not a.noncompact,a.section_rows,a.group_width,a.max_notes,
                              adaptive=a.adaptive_blocks,stop_after_chunks=a.stop_after_chunks,persist_pages=a.persist_pages,native_encoder=a.native_encoder,workers=a.workers,native_transport=a.native_transport)));return 0
    except (ValueError,OSError,EOFError) as e:p.exit(1,"GHX prefix resume: "+str(e)+"\n")
if __name__=="__main__":raise SystemExit(main())
