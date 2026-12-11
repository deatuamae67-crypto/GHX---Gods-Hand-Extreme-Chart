"""Experimental tag 35: complete-record dictionary and explicit per-note IDs.

Never register this tag with production readers or publish a GHX using it.
Every input record produces at least one ID bit before byte compression.
"""
import hashlib
import struct
import tempfile
import zlib
from collections import Counter
import ghx
import ghx_lzma
import ghx_paged as paged
import validate_paged
import train_models
from regional_models import CountingSink
import record_dictionary_inverse as independent

TAG=35
MAX=8<<20
NOTE=1<<20
U32=struct.Struct("<I")
BODY=struct.Struct("<II")
OUTER=struct.Struct("<BBI")
MODES=(0,1) # joint section+note, separate section column

def check(ok,message):
    if not ok:raise ValueError(message)

def width(count):
    return max(1,(count-1).bit_length())

def records(raw):
    pos=0
    while pos<len(raw):
        check(len(raw)-pos>=8,"short source record")
        section,n=ghx.RECORD.unpack_from(raw,pos)
        check(0<n<=NOTE and n<=len(raw)-pos-8,"source note extent")
        yield section,raw[pos+8:pos+8+n]
        pos+=8+n

def body(raw,mode):
    check(0<len(raw)<=MAX and mode in MODES,"dictionary source bounds")
    dictionary={};values=[];ids=[];sections=bytearray();size=BODY.size
    for section,note in records(raw):
        key=(U32.pack(section)+note) if mode==0 else note
        if key not in dictionary:
            dictionary[key]=len(values);values.append(key);size+=4+len(key)
        ids.append(dictionary[key])
        if mode==1:sections.extend(U32.pack(section))
        check(size+len(sections)+(len(ids)*width(len(values))+7)//8<=MAX,"dictionary body budget")
    check(ids,"empty dictionary")
    bits=bytearray();acc=used=0;w=width(len(values))
    for ident in ids:
        acc|=ident<<used;used+=w
        while used>=8:
            bits.append(acc&255);acc>>=8;used-=8
    if used:bits.append(acc)
    result=BODY.pack(len(ids),len(values))+b"".join(U32.pack(len(v))+v for v in values)+sections+bits
    check(len(result)<=MAX,"dictionary body extent")
    return bytes(result),len(ids),len(values),w

def unpack_body(data,mode,expected):
    check(BODY.size<=len(data)<=MAX,"dictionary body extent")
    count,distinct=BODY.unpack_from(data)
    check(0<distinct<=count<=expected//9,"dictionary counters")
    pos=BODY.size;values=[];seen=set()
    for _ in range(distinct):
        check(len(data)-pos>=4,"short dictionary length")
        n=U32.unpack_from(data,pos)[0];pos+=4
        check((4 if mode==0 else 0)<n<=NOTE+(4 if mode==0 else 0) and n<=len(data)-pos,"dictionary entry extent")
        entry=data[pos:pos+n];pos+=n
        check(entry not in seen,"duplicate dictionary entry")
        values.append(entry);seen.add(entry)
    sections=pos
    if mode==1:pos+=count*4
    w=width(distinct)
    check(pos<=len(data) and len(data)-pos==(count*w+7)//8,"dictionary ID extent")
    out=bytearray();acc=used=next_id=0
    for i in range(count):
        while used<w:
            acc|=data[pos]<<used;pos+=1;used+=8
        ident=acc&((1<<w)-1);acc>>=w;used-=w
        check(ident<distinct and ident<=next_id,"invalid dictionary ID order")
        if ident==next_id:next_id+=1
        entry=values[ident]
        section=U32.unpack_from(entry if mode==0 else data,0 if mode==0 else sections+4*i)[0]
        note=entry[4:] if mode==0 else entry
        check(8+len(note)<=expected-len(out),"dictionary decoded budget")
        out.extend(ghx.RECORD.pack(section,len(note)));out.extend(note)
    check(not acc and pos==len(data) and next_id==distinct and len(out)==expected,"dictionary padding, usage or count")
    return bytes(out)

def decode(payload,expected):
    check(type(expected) is int and 0<expected<=MAX and OUTER.size<len(payload)<=MAX,"dictionary payload extent")
    mode,codec,n=OUTER.unpack_from(payload);stored=payload[OUTER.size:]
    check(mode in MODES and codec in (0,1,21) and BODY.size<=n<=MAX,"dictionary outer header")
    if codec==0:data=stored
    elif codec==1:
        d=zlib.decompressobj();data=d.decompress(stored,n+1)
        check(d.eof and not d.unused_data and not d.unconsumed_tail,"dictionary deflate termination")
    else:data=ghx_lzma.decode(stored,n)
    check(len(data)==n,"dictionary body size")
    return unpack_body(data,mode,expected)

def candidates(raw):
    result=[]
    for mode in MODES:
        try:data,rows,distinct,w=body(raw,mode)
        except ValueError:continue # unavailable transform; never omit source records
        for codec,stored in ((0,data),(1,zlib.compress(data,9)),(21,ghx_lzma.candidates(data))):
            payload=OUTER.pack(mode,codec,len(data))+stored
            if len(payload)>MAX:continue
            if decode(payload,len(raw))!=raw or independent.decode(payload,len(raw))!=raw:
                raise ValueError("dictionary inverse mismatch")
            result.append((payload,dict(mode=mode,codec=codec,rows=rows,distinct=distinct,bits_per_id=w,body_bytes=len(data))))
    return result

def evaluate(source,max_notes,*,candidate_fn=candidates,tag=TAG):
    """Exact hypothetical archive serialization lengths; no tag-35 file."""
    initial=train_models.fingerprint(source);report=validate_paged.validate(source,max_notes)
    ordered=hashlib.sha256();stats=Counter()
    with paged.PagedReader(source) as reader:
        check(reader.base_revision==4 and reader.revision in (4,8),"expected ordinary/grouped compact baseline")
        group=reader.grouped.width if reader.revision==8 else 0
        with tempfile.TemporaryFile() as pages,tempfile.TemporaryFile() as entries:
            sink=CountingSink();sink.write(ghx.HEADER.pack(b"GHX1",reader.revision))
            spool=paged.PageSpool(pages,entries,reader.page_rows,reader.indexed,True)
            for i in range(reader.block_count):
                codec,n,size,digest,payload=reader.block_payload(i)
                raw=reader.decode_payload(codec,payload,size)
                check(ghx.digest(raw)==digest,"source block checksum")
                ordered.update(raw);options=candidate_fn(raw)
                if options:
                    candidate,info=min(options,key=lambda pair:(len(pair[0]),pair[0]))
                    check(info["rows"]==n,"source dictionary note count")
                    stats["eligible_blocks"]+=1
                    if len(candidate)<len(payload):
                        stats["replaced_blocks"]+=1;stats["payload_saved_bytes"]+=len(payload)-len(candidate)
                        stats["explicit_id_bits"]+=info["rows"]*info["bits_per_id"]
                        stats["mode_"+str(info["mode"])]+=1
                        codec,payload=tag,candidate
                bounds=[str(v) for v in reader.temporal[i]] if reader.indexed else None
                spool.append(sink.tell(),bounds)
                paged.write_block(sink,codec,n,size,digest,payload,True)
            spool.finish(sink,reader.root_chart,reader.total,group_width=group)
            size=sink.tell()
    check(ordered.hexdigest()==report["record_sha256"] and train_models.fingerprint(source)==initial,"source digest mismatch")
    baseline=source.stat().st_size
    return dict(notes=report["actual_notes"],source_bytes=baseline,hypothetical_bytes=size,
                best_bytes=min(baseline,size),beats_existing=size<baseline,
                stats=dict(stats),record_sha256=report["record_sha256"],published_archive=False)
