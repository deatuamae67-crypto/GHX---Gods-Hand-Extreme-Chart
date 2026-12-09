"""Research-only higher-order prediction of explicit GHX numeric tokens.

No production codec is assigned. Count complete candidate archives and
check raw-record equality using separate inverse paths.
"""
import argparse
from collections import Counter
import hashlib
import json
import lzma
from pathlib import Path
import tempfile
import zlib
import ghx
import ghx_columns as c
import ghx_paged as paged
from ghx_sections import SectionCopy
from regional_models import CountingSink
import train_models
import validate_ghx
import validate_paged

# Pascal finite-difference extrapolation; lower order until enough history.
COEFF=((),(1,),(2,-1),(3,-3,1),(4,-6,4,-1))
CHUNK=128
MODES=tuple(range(5))+tuple(range(5,10))+(10,11)

def key_for(lane,scale,conditioned):
    if not conditioned:return scale
    h=0
    for b in lane:h=(31*h+b)&15
    return 13*h+scale

def prediction(history,order):
    k=min(len(history),order)
    return sum(a*b for a,b in zip(COEFF[k],reversed(history)))

def remember(state,key,n):
    history=state.setdefault(key,[])
    history.append(n)
    if len(history)>4:del history[0]

def parse_rows(raw):
    pos=0;rows=[]
    while pos<len(raw):
        if len(raw)-pos<8:raise ValueError("truncated raw record")
        section,n=c.REC.unpack_from(raw,pos);pos+=8
        if not 0<n<=c.NOTE_LIMIT or n>len(raw)-pos:raise ValueError("invalid raw record length")
        note=raw[pos:pos+n];pos+=n
        if note[:1]!=b"[" or note[-1:]!=b"]":raise ValueError("invalid note frame")
        fields=note[1:-1].split(b",",3)
        if len(fields)<3:raise ValueError("missing numeric fields")
        rows.append((section,*fields[:3],b","+fields[3] if len(fields)==4 else b""))
    if not rows:raise ValueError("empty block")
    return rows

def numeric_stream(tokens,lanes,mode):
    """Fixed order or chunk-adaptive order; raw literal fallback per token."""
    conditioned=5<=mode<=9 or mode==11
    adaptive=mode>=10
    state={};out=bytearray((mode,))
    for start in range(0,len(tokens),CHUNK):
        batch=tokens[start:start+CHUNK];contexts=lanes[start:start+CHUNK]
        # All candidate orders see identical state updates. Store every
        # row's scale/literal and residual, including zero residuals.
        options=[bytearray() for _ in range(5)] if adaptive else [bytearray()]
        orders=range(5) if adaptive else (mode%5,)
        for token,lane in zip(batch,contexts):
            parsed=c.fixed_token(token)
            if parsed is None:
                for buf in options:buf.append(13);c.put_blob(buf,token)
                continue
            scale,n=parsed;key=key_for(lane,scale,conditioned)
            history=state.get(key,())
            for order,buf in zip(orders,options):
                buf.append(scale);c.put(buf,c.signed(n-prediction(history,order)))
            remember(state,key,n)
        if adaptive:
            best=min(range(5),key=lambda j:(len(options[j]),j))
            out.append(best);out+=options[best]
        else:out+=options[0]
        if len(out)>c.LIMIT:raise ValueError("predictor column exceeds limit")
    return bytes(out)

def decode_numeric(data,count,lanes):
    cur=c.Cursor(data);mode=cur.take(1)[0]
    if mode not in MODES:raise ValueError("invalid predictor mode")
    conditioned=5<=mode<=9 or mode==11
    state={};tokens=[]
    for base in range(0,count,CHUNK):
        order=cur.take(1)[0] if mode>=10 else mode%5
        if order>4:raise ValueError("invalid predictor order")
        for j in range(base,min(base+CHUNK,count)):
            scale=cur.take(1)[0]
            if scale==13:token=c.get_blob(cur)
            else:
                if scale>12:raise ValueError("invalid scale")
                key=key_for(lanes[j],scale,conditioned)
                n=prediction(state.get(key,()),order)+c.unsign(cur.var())
                token=c.spelling(scale,n);remember(state,key,n)
            tokens.append(token)
    if not cur.done():raise ValueError("trailing predictor tokens")
    return tokens

def choose(data,cache,maximum=False):
    if data not in cache:
        variants=[(0,data),(1,zlib.compress(data,9))]
        if maximum:
            import bz2
            variants.extend(((2,bz2.compress(data,9)),(3,lzma.compress(data,preset=6))))
        # All lengths and codec bytes charged, including directory overhead.
        def cost(item):
            codec,payload=item;head=bytearray((codec,));c.put(head,len(data));c.put(head,len(payload))
            return len(head)+len(payload),codec
        cache[data]=min(variants,key=cost)
    return cache[data]

def descriptor(data,codec,payload):
    out=bytearray((codec,));c.put(out,len(data));c.put(out,len(payload))
    return bytes(out)

def encode(raw,policy="all",maximum=False):
    rows=parse_rows(raw);count=len(rows);lanes=[r[2] for r in rows]
    section=bytearray();tail=bytearray();previous=0
    for r in rows:
        c.put(section,c.signed(r[0]-previous));previous=r[0];c.put_blob(tail,r[4])
    streams=[bytes(section)]
    cache={};used=[]
    for field in (1,2,3):
        tokens=[r[field] for r in rows]
        # Lane must be independently decodable before conditioned streams.
        modes=range(5) if policy=="fixed" else range(5) if field==2 and policy=="context" else range(10) if policy=="context" else (tuple(range(5))+(10,)) if field==2 else MODES
        if policy=="fixed":modes=range(5)
        if field==2:modes=tuple(m for m in modes if m<5 or m==10)
        candidates=[]
        for mode in modes:
            try:data=numeric_stream(tokens,lanes,mode)
            except ValueError:continue
            codec,payload=choose(data,cache,maximum)
            candidates.append((len(descriptor(data,codec,payload))+len(payload),mode,data))
        if not candidates:raise ValueError("no numeric candidate")
        _,mode,data=min(candidates,key=lambda x:(x[0],x[1]));streams.append(data);used.append(mode)
    streams.append(bytes(tail))
    if sum(map(len,streams))>c.LIMIT:raise ValueError("transformed columns exceed limit")
    head=bytearray();c.put(head,count);body=bytearray()
    for data in streams:
        codec,payload=choose(data,cache,maximum)
        head+=descriptor(data,codec,payload);body+=payload
    return bytes(head+body),used

def unpack_columns(payload,expected,decoder):
    cur=c.Cursor(payload);count=cur.var();entries=[];total=0
    if not 0<expected<=c.LIMIT or not 0<count<=expected//8:raise ValueError("invalid predictor row count")
    for i in range(5):
        codec=cur.take(1)[0];n=cur.var();stored=cur.var();total+=n
        if codec not in (0,1,2,3) or not count<=n<=c.LIMIT or not 0<stored<=n or total>c.LIMIT:
            raise ValueError("invalid predictor directory")
        entries.append((codec,n,stored))
    streams=[decoder(codec,cur.take(stored),n) for codec,n,stored in entries]
    if not cur.done():raise ValueError("trailing predictor payload")
    return count,streams

def decode(payload,expected):
    count,streams=unpack_columns(payload,expected,ghx.decompress)
    if streams[2][0] not in (0,1,2,3,4,10):raise ValueError("conditioned lane stream")
    lanes=decode_numeric(streams[2],count,[b""]*count)
    times=decode_numeric(streams[1],count,lanes);sustains=decode_numeric(streams[3],count,lanes)
    section=c.Cursor(streams[0]);tail=c.Cursor(streams[4]);out=bytearray();s=0
    for t,l,d in zip(times,lanes,sustains):
        s+=c.unsign(section.var());extra=c.get_blob(tail)
        if not 0<=s<2**32 or (extra and not extra.startswith(b",")):raise ValueError("invalid record fields")
        note=b"["+t+b","+l+b","+d+extra+b"]"
        if len(note)>c.NOTE_LIMIT or len(out)+8+len(note)>expected:raise ValueError("predictor output limit")
        out+=c.REC.pack(s,len(note))+note
    if len(out)!=expected or not section.done() or not tail.done():raise ValueError("predictor row/size mismatch")
    return bytes(out)

def independent_decode(payload,expected):
    """Separate arithmetic: finite difference table, then existing independent raw inverse."""
    count,streams=unpack_columns(payload,expected,validate_ghx.decode)
    def inverse(data,lanes):
        cur=c.Cursor(data);mode=cur.take(1)[0]
        if mode not in MODES:raise ValueError("unknown mode")
        state={};result=[]
        for i in range(count):
            if i%CHUNK==0:
                order=cur.take(1)[0] if mode>=10 else mode%5
                if order>4:raise ValueError("unknown order")
            scale=cur.take(1)[0]
            if scale==13:result.append(c.get_blob(cur));continue
            if scale>12:raise ValueError("invalid scale")
            h=0
            if 5<=mode<=9 or mode==11:
                for b in lanes[i]:h=(h*31+b)%16
            key=(h,scale);history=state.setdefault(key,[])
            # Sum the most recent backward finite differences of orders 0..k-1.
            level=list(reversed(history));p=0
            for _ in range(min(order,len(level))):
                p+=level[0];level=[a-b for a,b in zip(level,level[1:])]
            u=cur.var();n=p+(u//2 if u%2==0 else -(u//2)-1)
            if abs(n)>10**18:raise ValueError("coefficient overflow")
            digits=str(abs(n)).rjust(scale+1,"0")
            if scale:digits=digits[:-scale]+"."+digits[-scale:]
            result.append((("-" if n<0 else "")+digits).encode("ascii"))
            history.append(n)
            if len(history)>4:history.pop(0)
        if not cur.done():raise ValueError("trailing residuals")
        return result
    if streams[2][0] not in (0,1,2,3,4,10):raise ValueError("conditioned lane stream")
    lane=inverse(streams[2],[b""]*count)
    numeric=[inverse(streams[1],lane),lane,inverse(streams[3],lane)]
    # Independent existing inverse receives literal numeric tokens, rather
    # than reusing the reference decoder's record assembly.
    rebuilt=[streams[0]]
    for tokens in numeric:
        buf=bytearray()
        for token in tokens:buf.append(13);c.put_blob(buf,token)
        rebuilt.append(bytes(buf))
    rebuilt.append(streams[4])
    if sum(map(len,rebuilt))+24>c.LIMIT:raise ValueError("literal inverse exceeds limit")
    return validate_ghx.inverse_columns(c.HEAD.pack(count,*map(len,rebuilt))+b"".join(rebuilt),expected)

def evaluate(source,max_notes=ghx.DEFAULT_LIMIT,maximum=False):
    source=Path(source);initial=train_models.fingerprint(source)
    report=validate_paged.validate(source,max_notes);policies=("fixed","context","all")
    from contextlib import ExitStack
    with paged.PagedReader(source) as reader,ExitStack() as stack:
        if reader.revision not in (4,6):raise ValueError("predictor experiment requires revision 4/6")
        states={}
        for policy in policies:
            sink=CountingSink();sink.write(ghx.HEADER.pack(b"GHX1",reader.revision))
            p=stack.enter_context(tempfile.TemporaryFile());e=stack.enter_context(tempfile.TemporaryFile())
            states[policy]=(sink,paged.PageSpool(p,e,reader.page_rows,reader.indexed,True),Counter())
        ordered=hashlib.sha256()
        for i in range(reader.block_count):
            codec,n,size,digest,payload=reader.block_payload(i)
            raw=reader.decode_payload(codec,payload,size)
            if ghx.digest(raw)!=digest:raise ValueError("source block hash mismatch")
            ordered.update(raw);bounds=[str(v) for v in reader.temporal[i]] if reader.indexed else None
            for policy,(sink,spool,stats) in states.items():
                kind,data=codec,payload
                try:alternative,modes=encode(raw,policy,maximum)
                except ValueError:alternative=None
                if alternative is not None and len(alternative)<len(payload):
                    if decode(alternative,size)!=raw or independent_decode(alternative,size)!=raw:
                        raise ValueError("predictor inverse mismatch")
                    kind,data=30,alternative # hypothetical tag, only a counting sink
                    stats["blocks"]+=1;stats["saved"]+=len(payload)-len(data)
                    for mode in modes:stats[f"mode_{mode}"]+=1
                spool.append(sink.tell(),bounds);paged.write_block(sink,kind,n,size,digest,data,True)
        if ordered.hexdigest()!=report["record_sha256"]:raise ValueError("source record digest mismatch")
        results=[]
        for policy,(sink,spool,stats) in states.items():
            spool.finish(sink,reader.root_chart,reader.total,SectionCopy(reader.sections) if reader.revision==6 else None)
            results.append(dict(policy=policy,candidate_bytes=sink.tell(),**stats))
    if train_models.fingerprint(source)!=initial:raise ValueError("source changed")
    baseline={"policy":"existing","candidate_bytes":source.stat().st_size}
    return dict(actual_notes=report["actual_notes"],source_bytes=baseline["candidate_bytes"],candidates=results,
                smallest_cost=min([baseline]+results,key=lambda x:x["candidate_bytes"]),
                record_sha256=report["record_sha256"],published_archive=False)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("source")
    p.add_argument("--max-notes",type=int,default=ghx.DEFAULT_LIMIT);p.add_argument("--maximum",action="store_true")
    a=p.parse_args();print(json.dumps(evaluate(a.source,a.max_notes,a.maximum),indent=2))
if __name__=="__main__":main()
