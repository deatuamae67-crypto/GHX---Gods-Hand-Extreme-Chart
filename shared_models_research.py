"""Research-only shared column streams and lane-conditioned prediction.

Hypothetical tag 33 is never emitted into a real GHX archive.
All original per-row field tokens are preserved; groups contain byte
concatenations, not note aliases or repeat instructions.
"""
from collections import Counter
from functools import lru_cache
import hashlib
from pathlib import Path
import tempfile
import ghx
import ghx_columns as c
import ghx_lzma
import ghx_paged as paged
import ghx_predictor as predictor
import precision_research as p
import context_precision_research as ctx
from regional_models import CountingSink
import train_models
import validate_paged

TAG=33
LIMIT=2<<20  # research memory budget, not an ordinary GHX limit
ALL=31
MODES=(0,1,2)

def members(mask):return [i for i in range(5) if mask&(1<<i)]

def streams_for(raw,mode):
    if mode==0:
        data=c.transform(raw);rows,*sizes=c.HEAD.unpack_from(data);pos=c.HEAD.size
        streams=[]
        for n in sizes:streams.append(data[pos:pos+n]);pos+=n
    elif mode in (1,2):
        records=predictor.parse_rows(raw);rows=len(records)
        lanes=[r[2] for r in records];section=bytearray();tail=bytearray();previous=0
        for r in records:
            c.put(section,c.signed(r[0]-previous));previous=r[0];c.put_blob(tail,r[4])
        modes=(2,1,1) if mode==1 else (7,1,6)
        streams=[bytes(section)]
        for field,m in zip((1,2,3),modes):
            streams.append(predictor.numeric_stream([r[field] for r in records],lanes,m))
        streams.append(bytes(tail))
    else:raise ValueError("invalid transform mode")
    if not 0<rows or any(len(s)<rows for s in streams) or sum(map(len,streams))>LIMIT:
        raise ValueError("research column budget exceeded")
    return rows,streams

def group_descriptor(mask,codec,payload):
    out=bytearray((mask,codec));c.put(out,len(payload));return bytes(out)

def partition(groups):
    """Exact minimum-cost partition of five fields; 52 possible partitions."""
    @lru_cache(None)
    def best(mask):
        if not mask:return (0,())
        first=mask&-mask;subset=mask;winner=None
        while subset:
            if subset&first and subset in groups:
                n,rest=best(mask^subset)
                if n is not None:
                    candidate=(groups[subset][0]+n,(subset,)+rest)
                    if winner is None or candidate<winner:winner=candidate
            subset=(subset-1)&mask
        return winner if winner is not None else (None,())
    return best(ALL)

def encode(raw,mode,shared=True,context=False):
    rows,streams=streams_for(raw,mode);groups={}
    for mask in range(1,ALL+1):
        ids=members(mask)
        if not shared and len(ids)>1:continue
        data=b"".join(streams[i] for i in ids)
        codec,payload=ctx.choose(data) if context and len(ids)==1 else p.choose(data)
        # Exact descriptor cost; group decoded sizes derive from five lengths.
        wire=group_descriptor(mask,codec,payload)
        groups[mask]=(len(wire)+len(payload),codec,payload)
    _,masks=partition(groups)
    head=bytearray((mode,));c.put(head,rows)
    for s in streams:c.put(head,len(s))
    head.append(len(masks));body=bytearray();stats=Counter()
    for mask in masks:
        _,codec,payload=groups[mask]
        head+=group_descriptor(mask,codec,payload);body+=payload
        stats[f"fields_{len(members(mask))}"]+=1
        stats[f"codec_{codec}"]+=1
    result=bytes(head+body)
    if len(result)>c.LIMIT:raise ValueError("research payload exceeds block budget")
    return result,stats

def raw_predictor(rows,streams):
    """Construct a normal codec-30 stored-column payload for its inverse."""
    out=bytearray();c.put(out,rows)
    for s in streams:
        out.append(0);c.put(out,len(s));c.put(out,len(s))
    return bytes(out)+b"".join(streams)

def decode(payload,expected):
    if not 0<len(payload)<=c.LIMIT or not 0<expected<=c.LIMIT:raise ValueError("invalid extent")
    cur=c.Cursor(payload);mode=cur.take(1)[0];rows=cur.var();sizes=[cur.var() for _ in range(5)]
    if mode not in MODES or not 0<rows<=expected//8 or any(n<rows for n in sizes) or sum(sizes)>LIMIT:
        raise ValueError("invalid transform extent")
    count=cur.take(1)[0]
    if not 1<=count<=5:raise ValueError("invalid groups")
    mask_left=ALL;entries=[]
    for _ in range(count):
        mask,codec=cur.take(2);stored=cur.var()
        if not mask or mask&mask_left!=mask or not mask&(mask_left&-mask) or codec not in (0,1,7,21,31,32):
            raise ValueError("invalid group partition")
        ids=members(mask);n=sum(sizes[i] for i in ids)
        if not 0<stored<=n:raise ValueError("invalid group extent")
        entries.append((ids,codec,n,stored));mask_left^=mask
    if mask_left:raise ValueError("missing columns")
    streams=[None]*5
    for ids,codec,n,stored in entries:
        data=cur.take(stored)
        raw=ctx.decode(data,n) if codec==32 else p.decode(data,n) if codec==31 else ghx_lzma.decode(data,n) if codec==21 else ghx.decompress(codec,data,n)
        pos=0
        for i in ids:streams[i]=raw[pos:pos+sizes[i]];pos+=sizes[i]
        if pos!=len(raw):raise ValueError("group decoded extent mismatch")
    if not cur.done():raise ValueError("trailing data")
    if mode==0:return c.restore(c.HEAD.pack(rows,*sizes)+b"".join(streams),expected)
    return predictor.decode(raw_predictor(rows,streams),expected,ghx.decompress)

def evaluate(source,max_notes,context=False):
    import shared_models_inverse as independent
    source=Path(source);initial=train_models.fingerprint(source);report=validate_paged.validate(source,max_notes)
    policies=("separate","shared","joint");stats={k:Counter() for k in policies};ordered=hashlib.sha256()
    from contextlib import ExitStack
    with paged.PagedReader(source) as reader,ExitStack() as stack:
        if reader.revision!=8 or reader.base_revision!=4:raise ValueError("expected grouped base 4")
        states={}
        for policy in policies:
            sink=CountingSink();sink.write(ghx.HEADER.pack(b"GHX1",8))
            pages=stack.enter_context(tempfile.TemporaryFile());entries=stack.enter_context(tempfile.TemporaryFile())
            states[policy]=(sink,paged.PageSpool(pages,entries,reader.page_rows,reader.indexed,True))
        for i in range(reader.block_count):
            codec,n,size,digest,payload=reader.block_payload(i);raw=reader.decode_payload(codec,payload,size)
            if ghx.digest(raw)!=digest:raise ValueError("source block hash mismatch")
            ordered.update(raw);bounds=[str(v) for v in reader.temporal[i]] if reader.indexed else None
            candidates={}
            for mode,shared in ((0,False),(0,True),(1,True),(2,True)):
                try:alternative,modes=encode(raw,mode,shared,context)
                except ValueError:continue
                if decode(alternative,size)!=raw or independent.decode(alternative,size)!=raw:raise ValueError("inverse mismatch")
                candidates[(mode,shared)]=(alternative,modes)
            for policy in policies:
                allowed=((0,False),) if policy=="separate" else ((0,False),(0,True)) if policy=="shared" else tuple(candidates)
                choices=[(len(candidates[k][0]),k,candidates[k]) for k in allowed if k in candidates]
                kind,data=codec,payload
                if choices:
                    _,k,(alternative,modes)=min(choices,key=lambda x:(x[0],x[1]))
                    if len(alternative)<len(payload):
                        kind,data=TAG,alternative;stats[policy].update(modes)
                        stats[policy][f"transform_{k[0]}"]+=1;stats[policy]["replaced_blocks"]+=1
                sink,spool=states[policy];spool.append(sink.tell(),bounds)
                paged.write_block(sink,kind,n,size,digest,data,True)
        sizes={}
        for policy,(sink,spool) in states.items():
            spool.finish(sink,reader.root_chart,reader.total,group_width=reader.grouped.width)
            sizes[policy]=sink.tell()
        if ordered.hexdigest()!=report["record_sha256"]:raise ValueError("ordered digest mismatch")
    if train_models.fingerprint(source)!=initial:raise ValueError("source changed")
    baseline=source.stat().st_size
    return {"actual_notes":report["actual_notes"],"source_bytes":baseline,"hypothetical_bytes":sizes,
            "selected_bytes":{k:min(v,baseline) for k,v in sizes.items()},"stats":{k:dict(v) for k,v in stats.items()},
            "record_sha256":report["record_sha256"],"published_archive":False}
