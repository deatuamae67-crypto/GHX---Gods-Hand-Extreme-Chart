"""Research-only contextual high-precision rANS. One transition per byte."""
from bisect import bisect_right
from collections import Counter,defaultdict
import hashlib
from pathlib import Path
import tempfile
import ghx
import ghx_columns as c
import ghx_lzma
import ghx_paged as paged
import precision_research as p
from regional_models import CountingSink
import train_models
import validate_paged

MODES=(1,2,3)
PRECISIONS=(12,16,20,24)
BUCKETS=16
MAX_CONTEXTS=16
TAG=32  # counting sink only
LOW=1<<31

def key(history,order):
    if order==1:return history&15
    if order==2:return ((history>>8)*13+history*7)&15
    return ((history>>16)*11+(history>>8)*13+history*7)&15

def normalize(counts,precision):
    total=sum(counts.values());counts=counts.copy()
    if len(counts)==1:counts[(next(iter(counts))+1)&255]=0
    scale=1<<precision;free=scale-len(counts)
    f={b:1+n*free//total for b,n in counts.items()}
    for b in sorted(counts,key=lambda b:(-(counts[b]*free%total),b))[:scale-sum(f.values())]:f[b]+=1
    return f

def table(f):
    out=bytearray();c.put(out,len(f));starts={};pos=0
    for i,b in enumerate(sorted(f)):
        out.append(b);starts[b]=pos;pos+=f[b]
        if i+1<len(f):c.put(out,f[b])
    return bytes(out),starts

def encode(data,order,precision,budget):
    if not 0<len(data)<=c.LIMIT or order not in MODES or precision not in PRECISIONS or budget not in (2,4,8,16):
        raise ValueError("invalid contextual input")
    counts=defaultdict(Counter);history=0;keys=bytearray()
    for b in data:
        k=key(history,order);keys.append(k);counts[k][b]+=1
        history=((history<<8)|b)&0xffffff
    # Rank by sample count; fall back to a model trained on all unselected contexts.
    selected=sorted(counts,key=lambda k:(-sum(counts[k].values()),k))[:budget]
    selected=set(selected);fallback=Counter()
    for k,f in counts.items():
        if k not in selected:fallback.update(f)
    # Mandatory fallback, even if all contexts are selected.
    if not fallback:fallback=Counter(data)
    tables={16:normalize(fallback,precision)}
    for k in sorted(selected):tables[k]=normalize(counts[k],precision)
    head=bytearray((order,precision,len(selected)));starts={}
    for k in [16]+sorted(selected):
        if k!=16:head.append(k)
        wire,starts[k]=table(tables[k]);head+=wire
    state=LOW;body=bytearray();threshold=(LOW>>precision)<<8
    for b,k in zip(reversed(data),reversed(keys)):
        k=k if k in selected else 16
        f=tables[k][b]
        while state>=threshold*f:body.append(state&255);state>>=8
        q,r=divmod(state,f);state=(q<<precision)+r+starts[k][b]
    return bytes(head)+state.to_bytes(5,"little")+bytes(reversed(body))

def read_table(cur,precision):
    n=cur.var();scale=1<<precision
    if not 2<=n<=256:raise ValueError("invalid alphabet")
    symbols=[];starts=[];freq=[];pos=0
    for i in range(n):
        b=cur.take(1)[0];f=cur.var() if i+1<n else scale-pos
        if symbols and b<=symbols[-1] or not 0<f<=scale-pos-(n-i-1):raise ValueError("invalid table")
        symbols.append(b);starts.append(pos);freq.append(f);pos+=f
    if pos!=scale:raise ValueError("invalid sum")
    return symbols,starts,freq

def decode(data,size):
    if not 0<size<=c.LIMIT or not 0<len(data)<=c.LIMIT:raise ValueError("invalid extent")
    cur=c.Cursor(data);order,precision,n=cur.take(3)
    if order not in MODES or precision not in PRECISIONS or not 1<=n<=MAX_CONTEXTS:raise ValueError("invalid contextual header")
    tables={16:read_table(cur,precision)};prev=-1
    for _ in range(n):
        k=cur.take(1)[0]
        if not prev<k<16:raise ValueError("invalid context")
        tables[k]=read_table(cur,precision);prev=k
    state=int.from_bytes(cur.take(5),"little")
    if not LOW<=state<LOW*256:raise ValueError("invalid state")
    out=bytearray();history=0;mask=(1<<precision)-1
    for _ in range(size):
        symbols,starts,freq=tables.get(key(history,order),tables[16])
        slot=state&mask;i=bisect_right(starts,slot)-1;b=symbols[i]
        out.append(b);history=((history<<8)|b)&0xffffff
        state=freq[i]*(state>>precision)+slot-starts[i]
        while state<LOW:state=(state<<8)|cur.take(1)[0]
    if state!=LOW or not cur.done():raise ValueError("invalid terminal state")
    return bytes(out)

def choose(data,exhaustive=False):
    # The existing high precision order-zero candidate remains eligible.
    codec,payload=p.choose(data)
    options=[(codec,payload)]
    # Bound the research search; all candidates have full tables charged.
    precisions=PRECISIONS if exhaustive else (12,16)
    budgets=(2,4,8,16) if exhaustive else (4,16)
    for order in MODES:
        for precision in precisions:
            for budget in budgets:
                options.append((TAG,encode(data,order,precision,budget)))
    def cost(item):
        codec,data2=item;desc=bytearray((codec,));c.put(desc,len(data));c.put(desc,len(data2))
        return len(desc)+len(data2),codec,data2[:3]
    return min(options,key=cost)

def columns(raw,exhaustive=False):
    filtered=c.transform(raw)
    if len(filtered)>c.LIMIT:raise ValueError("transformed extent")
    count,*sizes=c.HEAD.unpack_from(filtered);pos=c.HEAD.size
    head=bytearray();body=bytearray();c.put(head,count);stats=Counter()
    for n in sizes:
        data=filtered[pos:pos+n];pos+=n
        codec,payload=choose(data,exhaustive)
        head.append(codec);c.put(head,n);c.put(head,len(payload));body.extend(payload)
        if codec==TAG:stats[f"context_order_{payload[0]}_precision_{payload[1]}"]+=1
        elif codec==p.TAG:stats[f"order0_precision_{payload[0]}"]+=1
        else:stats[f"codec_{codec}"]+=1
    result=bytes(head+body)
    if len(result)>c.LIMIT:raise ValueError("payload extent")
    return result,stats

def decode_columns(payload,expected):
    if not 0<len(payload)<=c.LIMIT or not 0<expected<=c.LIMIT:raise ValueError("invalid extent")
    cur=c.Cursor(payload);count=cur.var();entries=[];total=24
    if not 0<count<=expected//8:raise ValueError("invalid rows")
    for _ in range(5):
        codec=cur.take(1)[0];n=cur.var();stored=cur.var();total+=n
        if codec not in (0,1,7,21,p.TAG,TAG) or not count<=n<=c.LIMIT or not 0<stored<=n or total>c.LIMIT:
            raise ValueError("invalid column")
        entries.append((codec,n,stored))
    streams=[]
    for codec,n,stored in entries:
        data=cur.take(stored)
        streams.append(decode(data,n) if codec==TAG else p.decode(data,n) if codec==p.TAG else ghx_lzma.decode(data,n) if codec==21 else ghx.decompress(codec,data,n))
    if not cur.done():raise ValueError("trailing data")
    return c.restore(c.HEAD.pack(count,*map(len,streams))+b"".join(streams),expected)

def evaluate(source,max_notes,exhaustive=False):
    import context_precision_inverse as inverse
    source=Path(source);initial=train_models.fingerprint(source);report=validate_paged.validate(source,max_notes)
    stats=Counter();ordered=hashlib.sha256()
    with paged.PagedReader(source) as reader,tempfile.TemporaryFile() as pages,tempfile.TemporaryFile() as entries:
        if reader.revision!=8 or reader.base_revision!=4:raise ValueError("expected grouped base 4")
        sink=CountingSink();sink.write(ghx.HEADER.pack(b"GHX1",8))
        spool=paged.PageSpool(pages,entries,reader.page_rows,reader.indexed,True)
        for i in range(reader.block_count):
            codec,n,size,digest,payload=reader.block_payload(i)
            raw=reader.decode_payload(codec,payload,size)
            if ghx.digest(raw)!=digest:raise ValueError("block digest mismatch")
            ordered.update(raw);kind,data=codec,payload
            try:alternative,modes=columns(raw,exhaustive)
            except ValueError:alternative=None
            if alternative is not None:
                if decode_columns(alternative,size)!=raw or inverse.columns(alternative,size)!=raw:raise ValueError("inverse mismatch")
                stats.update(modes)
                if len(alternative)<len(payload):
                    kind,data=TAG,alternative;stats["replaced_blocks"]+=1
                    stats["payload_bytes_saved"]+=len(payload)-len(data)
            bounds=[str(v) for v in reader.temporal[i]] if reader.indexed else None
            spool.append(sink.tell(),bounds);paged.write_block(sink,kind,n,size,digest,data,True)
        spool.finish(sink,reader.root_chart,reader.total,group_width=reader.grouped.width)
        if ordered.hexdigest()!=report["record_sha256"]:raise ValueError("ordered digest mismatch")
        hypothetical=sink.tell()
    if train_models.fingerprint(source)!=initial:raise ValueError("source changed")
    return {"actual_notes":report["actual_notes"],"source_bytes":source.stat().st_size,"hypothetical_bytes":hypothetical,
            "selected_bytes":min(hypothetical,source.stat().st_size),"record_sha256":report["record_sha256"],
            "stats":dict(stats),"published_archive":False}
