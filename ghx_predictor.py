"""Codec 30: exact high-order predictors with independent numeric column modes."""
import zlib
import lzma
import ghx_columns as c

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
                for buf in options:
                    if buf is not None:buf.append(13);c.put_blob(buf,token)
                continue
            scale,n=parsed;key=key_for(lane,scale,conditioned)
            history=state.get(key,())
            for order,buf in zip(orders,options):
                if buf is None:continue
                residual=c.signed(n-prediction(history,order))
                if residual>=2**64:options[order if adaptive else 0]=None;continue
                buf.append(scale);c.put(buf,residual)
            remember(state,key,n)
        if adaptive:
            valid=[j for j in range(5) if options[j] is not None]
            if not valid:raise ValueError("unrepresentable residual")
            best=min(valid,key=lambda j:(len(options[j]),j))
            out.append(best);out+=options[best]
        else:
            if options[0] is None:raise ValueError("unrepresentable residual")
            out+=options[0]
        if len(out)>c.LIMIT:raise ValueError("predictor column exceeds limit")
    return bytes(out)

def decode_numeric(data,count,lanes):
    cur=c.Cursor(data);mode=cur.take(1)[0]
    if mode not in MODES:raise ValueError("invalid predictor mode")
    conditioned=5<=mode<=9 or mode==11
    state={};tokens=[];size=0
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
            size+=len(token)
            if size>c.LIMIT:raise ValueError("numeric output exceeds limit")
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
        if len(cache)>=8:cache.clear()
        cache[data]=min(variants,key=cost)
    return cache[data]

def descriptor(data,codec,payload):
    out=bytearray((codec,));c.put(out,len(data));c.put(out,len(payload))
    return bytes(out)

def encode(raw,policy="all",maximum=False):
    if policy not in ("fixed","context","all") or not 0<len(raw)<=c.LIMIT:raise ValueError("invalid predictor input")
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
            candidate=(len(descriptor(data,codec,payload))+len(payload),mode,data)
            if not candidates or candidate[:2]<candidates[0][:2]:candidates=[candidate]
        if not candidates:raise ValueError("no numeric candidate")
        _,mode,data=min(candidates,key=lambda x:(x[0],x[1]));streams.append(data);used.append(mode)
    streams.append(bytes(tail))
    if sum(map(len,streams))>c.LIMIT:raise ValueError("transformed columns exceed limit")
    head=bytearray();c.put(head,count);body=bytearray()
    for data in streams:
        codec,payload=choose(data,cache,maximum)
        head+=descriptor(data,codec,payload);body+=payload
    if len(head)+len(body)>c.LIMIT:raise ValueError("predictor payload exceeds limit")
    return bytes(head+body),used

def unpack_columns(payload,expected,decoder):
    if not 0<len(payload)<=c.LIMIT:raise ValueError("invalid predictor payload size")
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

class NumericReader:
    def __init__(self,data,allow_context=True):
        self.cur=c.Cursor(data);self.mode=self.cur.take(1)[0]
        if self.mode not in MODES or (not allow_context and self.mode not in (0,1,2,3,4,10)):
            raise ValueError("invalid predictor mode")
        self.state={};self.index=0;self.order=0
        self.conditioned=5<=self.mode<=9 or self.mode==11
    def next(self,lane=b""):
        cur=self.cur
        if self.index%CHUNK==0:
            self.order=cur.take(1)[0] if self.mode>=10 else self.mode%5
            if self.order>4:raise ValueError("invalid predictor order")
        self.index+=1
        scale=cur.take(1)[0]
        if scale==13:return c.get_blob(cur)
        if scale>12:raise ValueError("invalid scale")
        key=key_for(lane,scale,self.conditioned)
        n=prediction(self.state.get(key,()),self.order)+c.unsign(cur.var())
        token=c.spelling(scale,n);remember(self.state,key,n)
        return token

def decode(payload,expected,decoder):
    count,streams=unpack_columns(payload,expected,decoder)
    time=NumericReader(streams[1]);lane=NumericReader(streams[2],False);sustain=NumericReader(streams[3])
    section=c.Cursor(streams[0]);tail=c.Cursor(streams[4]);out=bytearray();s=0
    for _ in range(count):
        s+=c.unsign(section.var());extra=c.get_blob(tail)
        if not 0<=s<2**32 or (extra and not extra.startswith(b",")):raise ValueError("invalid record fields")
        l=lane.next();t=time.next(l);d=sustain.next(l)
        n=4+len(t)+len(l)+len(d)+len(extra)
        if n>c.NOTE_LIMIT or len(out)+8+n>expected:raise ValueError("predictor output limit")
        note=b"["+t+b","+l+b","+d+extra+b"]"
        out+=c.REC.pack(s,n)+note
    if len(out)!=expected or not all(cur.done() for cur in (section,tail,time.cur,lane.cur,sustain.cur)):
        raise ValueError("predictor row/size mismatch")
    return bytes(out)
