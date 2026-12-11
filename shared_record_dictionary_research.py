"""Hypothetical tag 37: shared exact record dictionary; no production emission.

Bank prelude after the GHX header is charged in full, including its hash.
Every encoded record has a fixed-width ID, at least one bit before ordinary
byte compression. No repeat counts, procedural records or shared note frames.
"""
from collections import Counter
from contextlib import ExitStack
import hashlib
from pathlib import Path
import struct
import tempfile
import zlib
import ghx
import ghx_lzma
import ghx_paged as paged
import record_dictionary_research as local
import shared_record_dictionary_inverse as independent
import train_models
import validate_paged
from regional_models import CountingSink

TAG=37
MAX=8<<20
NOTE=1<<20
BANK_LIMIT=1<<20
TRAIN_LIMIT=4<<20
TRAIN_ENTRIES=16384
BANK_SIZES=(16,256,4096)
# Escape ID costs one extra bit at exact powers of two. Keep all
# previous bank sizes and add bounded candidates immediately below them.
WIDTH_BANK_SIZES=(1,3,7,15,16,31,63,127,255,256,511,1023,2047,4095,4096)
BANK=struct.Struct("<4sBBII32s")
BLOCK=struct.Struct("<BI")
U32=struct.Struct("<I")

def check(ok,msg):
    if not ok:raise ValueError(msg)

def compress(data):
    return min(((0,data),(1,zlib.compress(data,9)),(21,ghx_lzma.candidates(data))),
               key=lambda v:(len(v[1]),v[0]))

def expand(codec,data,n,limit):
    check(0<n<=limit and 0<len(data)<=limit,"shared dictionary byte extent")
    if codec==0:raw=data
    elif codec==1:
        d=zlib.decompressobj()
        try:raw=d.decompress(data,n+1)
        except zlib.error as e:raise ValueError("invalid shared deflate") from e
        check(d.eof and not d.unused_data and not d.unconsumed_tail,"shared deflate termination")
    elif codec==21:raw=ghx_lzma.decode(data,n)
    else:raise ValueError("unknown shared byte codec")
    check(len(raw)==n,"shared expanded size")
    return raw

def key_for(section,note,mode):
    return U32.pack(section)+note if mode==0 else note

class Trainer:
    """Bounded first-seen candidate admission, then cross-block frequency rank."""
    def __init__(self,mode):
        check(mode in (0,1),"invalid dictionary mode")
        self.mode=mode;self.stats={};self.charge=0
    def observe(self,raw,ordinal):
        for section,note in local.records(raw):
            key=key_for(section,note,self.mode)
            stat=self.stats.get(key)
            if stat is None:
                if len(self.stats)>=TRAIN_ENTRIES or len(key)+4>TRAIN_LIMIT-self.charge:continue
                stat=[0,0,-1];self.stats[key]=stat;self.charge+=len(key)+4
            stat[0]+=1
            if stat[2]!=ordinal:stat[1]+=1;stat[2]=ordinal
    def bank(self,limit):
        check(type(limit) is int and 1<=limit<=4096,"invalid shared dictionary size")
        ranked=sorted((k for k,v in self.stats.items() if v[1]>=2),
                      key=lambda k:(-self.stats[k][1],-self.stats[k][0],k))
        entries=[];charge=4
        for key in ranked:
            if len(entries)>=limit:break
            if len(key)+4>BANK_LIMIT-charge:continue
            entries.append(key);charge+=4+len(key)
        return tuple(entries)

def encode_bank(mode,entries):
    check(mode in (0,1) and 0<len(entries)<=4096 and len(set(entries))==len(entries),"invalid shared bank")
    data=bytearray(U32.pack(len(entries)))
    for key in entries:
        prefix=4 if mode==0 else 0
        check(prefix<len(key)<=NOTE+prefix and 4+len(key)<=BANK_LIMIT-len(data),"shared bank entry extent")
        data+=U32.pack(len(key))+key
    raw=bytes(data);codec,stored=compress(raw)
    wire=BANK.pack(b"GXD1",mode,codec,len(raw),len(stored),hashlib.sha256(raw).digest())+stored
    check(decode_bank(wire)==(mode,entries) and independent.bank(wire)==(mode,entries),"shared bank inverse mismatch")
    return wire

def decode_bank(wire):
    check(BANK.size<len(wire)<=BANK.size+BANK_LIMIT,"shared bank wire extent")
    magic,mode,codec,n,stored,digest=BANK.unpack_from(wire)
    check(magic==b"GXD1" and mode in (0,1) and stored==len(wire)-BANK.size,"shared bank header")
    data=expand(codec,wire[BANK.size:],n,BANK_LIMIT)
    check(hashlib.sha256(data).digest()==digest and len(data)>=4,"shared bank checksum")
    count=U32.unpack_from(data)[0];check(0<count<=4096,"shared bank count")
    entries=[];seen=set();pos=4
    for _ in range(count):
        check(len(data)-pos>=4,"truncated shared bank")
        size=U32.unpack_from(data,pos)[0];pos+=4;prefix=4 if mode==0 else 0
        check(prefix<size<=NOTE+prefix and size<=len(data)-pos,"shared bank entry")
        key=data[pos:pos+size];pos+=size;check(key not in seen,"duplicate shared bank entry")
        entries.append(key);seen.add(key)
    check(pos==len(data),"trailing shared bank data")
    return mode,tuple(entries)

def encode_block(raw,mode,entries,lookup):
    check(0<len(raw)<=MAX,"invalid shared block")
    ids=bytearray();sections=bytearray();acc=used=rows=0
    w=max(1,(len(entries)-1).bit_length())
    for section,note in local.records(raw):
        ident=lookup.get(key_for(section,note,mode))
        if ident is None:return None # keep existing physical codec for this block
        if mode:sections+=U32.pack(section)
        acc|=ident<<used;used+=w;rows+=1
        while used>=8:ids.append(acc&255);acc>>=8;used-=8
        if 4+len(sections)+len(ids)+bool(used)>MAX:return None
    if used:ids.append(acc)
    check(rows>0,"empty shared block")
    data=U32.pack(rows)+sections+ids;codec,stored=compress(data)
    wire=BLOCK.pack(codec,len(data))+stored
    if len(wire)>MAX:return None
    check(decode_block(wire,len(raw),mode,entries)==raw and independent.block(wire,len(raw),mode,entries)==raw,
          "shared block inverse mismatch")
    return wire,rows,w

def decode_block(wire,expected,mode,entries):
    check(type(expected) is int and 0<expected<=MAX and BLOCK.size<len(wire)<=MAX and mode in (0,1)
          and 0<len(entries)<=4096,"shared block extent")
    codec,n=BLOCK.unpack_from(wire);data=expand(codec,wire[BLOCK.size:],n,MAX)
    check(len(data)>=4,"short shared block")
    rows=U32.unpack_from(data)[0];check(0<rows<=expected//9,"shared block rows")
    w=max(1,(len(entries)-1).bit_length());pos=4+4*rows*mode
    check(pos<=len(data) and len(data)-pos==(rows*w+7)//8,"shared ID extent")
    acc=used=0;out=bytearray()
    for i in range(rows):
        while used<w:acc|=data[pos]<<used;pos+=1;used+=8
        ident=acc&((1<<w)-1);acc>>=w;used-=w;check(ident<len(entries),"invalid shared ID")
        key=entries[ident]
        section=key[:4] if mode==0 else data[4+4*i:8+4*i]
        note=key[4:] if mode==0 else key
        check(0<len(note)<=NOTE and 8+len(note)<=expected-len(out),"shared decoded budget")
        out+=section+U32.pack(len(note))+note
    check(pos==len(data) and not acc and len(out)==expected,"shared decoded extent or padding")
    return bytes(out)

def select_candidate(codec,payload,candidates,rows):
    """Keep the original on ties; choose the smallest verified candidate."""
    selected,data,width=codec,payload,0
    for tag,candidate in candidates:
        if candidate is None:continue
        wire,count,bits=candidate
        check(count==rows,"shared block count")
        if len(wire)<len(data):selected,data,width=tag,wire,bits
    return selected,data,width


def evaluate(source,max_notes,*,variants=None,bank_sizes=BANK_SIZES,mixed=False):
    if variants is None:variants=((TAG,encode_block),)
    variants=tuple(variants)
    check(0<len(variants)<=2 and len({tag for tag,_ in variants})==len(variants)
          and all(type(tag) is int and tag in (37,38) for tag,_ in variants),"invalid research variants")
    check(not mixed or len(variants)==2,"mixed search requires both variants")
    policies=variants+(("mixed",None),) if mixed else variants
    bank_sizes=tuple(bank_sizes)
    check(0<len(bank_sizes)<=len(WIDTH_BANK_SIZES) and len(set(bank_sizes))==len(bank_sizes)
          and all(type(v) is int and 1<=v<=4096 for v in bank_sizes),"invalid bank size search")
    source=Path(source);initial=train_models.fingerprint(source);report=validate_paged.validate(source,max_notes)
    trainers=[Trainer(0),Trainer(1)]
    with paged.PagedReader(source) as reader:
        check(reader.base_revision==4 and reader.revision in (4,8),"requires rev4/grouped rev4")
        group=reader.grouped.width if reader.revision==8 else 0
        ordered=hashlib.sha256()
        for i in range(reader.block_count):
            codec,n,size,digest,payload=reader.block_payload(i)
            raw=reader.decode_payload(codec,payload,size)
            check(ghx.digest(raw)==digest,"source block hash mismatch")
            ordered.update(raw)
            for trainer in trainers:trainer.observe(raw,i)
        check(ordered.hexdigest()==report["record_sha256"],"training digest mismatch")
        with ExitStack() as stack:
            states=[]
            for trainer in trainers:
                seen=set()
                for limit in bank_sizes:
                    entries=trainer.bank(limit)
                    if not entries or entries in seen:continue
                    seen.add(entries);mode=trainer.mode;wire=encode_bank(mode,entries)
                    lookup={v:i for i,v in enumerate(entries)}
                    for tag,encoder in policies:
                        sink=CountingSink()
                        # Hypothetical extension: bank prelude immediately
                        # after header, with all subsequent offsets charged.
                        sink.write(ghx.HEADER.pack(b"GHX1",reader.revision));sink.write(wire)
                        pages=stack.enter_context(tempfile.TemporaryFile());directory=stack.enter_context(tempfile.TemporaryFile())
                        spool=paged.PageSpool(pages,directory,reader.page_rows,reader.indexed,True)
                        states.append((mode,entries,lookup,sink,spool,len(wire),Counter(),tag,encoder))
            ordered=hashlib.sha256()
            for i in range(reader.block_count):
                codec,n,size,digest,payload=reader.block_payload(i)
                raw=reader.decode_payload(codec,payload,size)
                check(ghx.digest(raw)==digest,"source block hash mismatch");ordered.update(raw)
                bounds=[str(v) for v in reader.temporal[i]] if reader.indexed else None
                # Each bank's states are adjacent. Cache only that bank's
                # at most two payloads, and reset on each physical block.
                current_lookup=None;cached={}
                for mode,entries,lookup,sink,spool,bank_bytes,stats,tag,encoder in states:
                    if lookup is not current_lookup:
                        current_lookup=lookup;cached={}
                    if tag=="mixed":
                        choices=tuple((t,cached[t]) for t,_ in variants)
                    else:
                        candidate=encoder(raw,mode,entries,lookup)
                        cached[tag]=candidate;choices=((tag,candidate),)
                    if any(c is not None for _,c in choices):
                        stats["covered_blocks"]+=1
                    selected,data,width=select_candidate(codec,payload,choices,n)
                    if selected!=codec:
                        stats["replaced_blocks"]+=1
                        stats["selected_tag_"+str(selected)]+=1
                        stats["payload_saved_bytes"]+=len(payload)-len(data)
                        stats["explicit_id_bits"]+=n*width
                    spool.append(sink.tell(),bounds);paged.write_block(sink,selected,n,size,digest,data,True)
            check(ordered.hexdigest()==report["record_sha256"],"evaluation digest mismatch")
            results=[]
            for mode,entries,lookup,sink,spool,bank_bytes,stats,tag,encoder in states:
                spool.finish(sink,reader.root_chart,reader.total,group_width=group)
                results.append(dict(tag=tag,mode=mode,entries=len(entries),bank_bytes=bank_bytes,archive_bytes=sink.tell(),stats=dict(stats)))
    check(train_models.fingerprint(source)==initial,"archive changed during research")
    baseline=source.stat().st_size
    eligible=[r for r in results if r["stats"].get("replaced_blocks")]
    best=min(eligible,key=lambda x:x["archive_bytes"]) if eligible else None
    size=min(baseline,best["archive_bytes"]) if best else baseline
    return dict(notes=report["actual_notes"],source_bytes=baseline,best_bytes=size,beats_existing=size<baseline,
                candidates=results,record_sha256=report["record_sha256"],published_archive=False)
