"""Tag 52: exact sparse context metadata, preserving tag-51 note stream.
No change to the entropy transitions, dictionary or checkpoint grammar.
"""
import hashlib
import wide_context_entropy_research as w

TAG=52
MAX=w.MAX
STRIDES=w.STRIDES
require=w.require


def pack(values,width):
    out=bytearray();acc=bits=0
    for v in values:
        require(0<=v<1<<width,'model packed value')
        acc|=v<<bits;bits+=width
        while bits>=8:out.append(acc&255);acc>>=8;bits-=8
    if bits:out.append(acc)
    return bytes(out)


def bitmap(ids,k):
    out=bytearray((k+7)//8)
    for i in ids:out[i//8]|=1<<(i%8)
    return bytes(out)


def uniform(ids,k):
    n=len(ids);f=[0]*k
    for j,i in enumerate(ids):f[i]=w.SCALE//n+int(j<w.SCALE%n)
    return tuple(f)


def table_options(f,previous,*,small=False):
    k=len(f);ids=[i for i,v in enumerate(f) if v];n=len(ids)
    require(((2<=k<=256) if small else (257<=k<=4096)) and all(0<=v<=w.SCALE for v in f) and sum(f)==(w.SCALE if n else 0),'model bounds')
    if not n:return [b'\x04']
    values=[f[i]-1 for i in ids[:-1]]
    width=max(values,default=0).bit_length();residual=bytes((width,))+pack(values,width)
    options=[b'\0'+w.pack_models((f,)),
             b'\1'+bitmap(ids,k)+residual,
             b'\2'+w.U16.pack(n)+pack(ids,(k-1).bit_length())+residual]
    if small and n==1:options.append(bytes((7,ids[0])))
    for j,prior in enumerate(previous):
        if f==prior:options.append(bytes((3,j)))
        if ids==[i for i,v in enumerate(prior) if v]:options.append(bytes((6,j))+residual)
    if f==uniform(ids,k):options.append(b'\5'+bitmap(ids,k))
    return options


def pack_models(models,*,small=False):
    """Search full-table representations before choosing raw or DEFLATE."""
    choices=[table_options(f,models[:j],small=small) for j,f in enumerate(models)]
    results=[]
    for preferred in (None,0,1,2):
        tables=[min(options,key=lambda b:(len(b),b)) if preferred is None else
                min((b for b in options if b[0]==preferred),key=lambda b:(len(b),b),
                    default=min(options,key=lambda b:(len(b),b))) for options in choices]
        raw=b''.join(tables);mode,data=w.stored(raw)
        results.append((mode,data,raw,tuple(b[0] for b in tables)))
    return min(results,key=lambda t:(len(t[1]),t[0],t[1],t[2]))


def unpack_models(data,k,contexts,*,small=False):
    require((2<=k<=256 and contexts in (1,4,16,64)) if small else (257<=k<=4096 and contexts in (4,16)),'model dimensions')
    pos=0;models=[]
    def take(n):
        nonlocal pos
        require(0<=n<=len(data)-pos,'short compact model')
        out=data[pos:pos+n];pos+=n;return out
    def u8():return take(1)[0]
    def u16():return w.U16.unpack(take(2))[0]
    def unpack(n,width):
        require(0<=width<=16,'model width')
        bits=n*width;raw=take((bits+7)//8)
        if bits%8:require(raw[-1]>>(bits%8)==0,'model padding')
        acc=int.from_bytes(raw,'little');mask=(1<<width)-1
        return [(acc>>(i*width))&mask for i in range(n)]
    def support():
        raw=take((k+7)//8)
        if k%8:require(raw[-1]>>(k%8)==0,'support padding')
        return [i for i in range(k) if raw[i//8]&(1<<(i%8))]
    def previous():
        j=u8();require(j<len(models),'model reference');return models[j]
    def frequencies(ids):
        require(bool(ids),'empty active support')
        f=[0]*k
        values=[v+1 for v in unpack(len(ids)-1,u8())]
        values.append(w.SCALE-sum(values))
        require(min(values)>0 and max(values)<=w.SCALE,'inferred frequency')
        for i,v in zip(ids,values):f[i]=v
        return tuple(f)
    for _ in range(contexts):
        mode=u8()
        if mode==0:
            n=u16();require(n<=k,'raw support count')
            raw=w.U16.pack(n)+take(4*n);f=w.unpack_models(raw,k,1)[0]
        elif mode==1:f=frequencies(support())
        elif mode==2:
            n=u16();require(0<n<=k,'support count')
            ids=unpack(n,(k-1).bit_length());require(ids==sorted(set(ids)) and ids[-1]<k,'support order')
            f=frequencies(ids)
        elif mode==3:f=previous()
        elif mode==4:f=(0,)*k
        elif mode==5:
            ids=support();require(bool(ids),'empty uniform support');f=uniform(ids,k)
        elif mode==6:f=frequencies([i for i,v in enumerate(previous()) if v])
        elif mode==7 and small:
            i=u8();require(i<k,'singleton symbol');f=uniform([i],k)
        else:raise ValueError('unknown compact model mode')
        models.append(f)
    require(pos==len(data),'trailing compact model bytes')
    return tuple(models)


class View(w.View):
    @staticmethod
    def model_extent(fr,k,contexts):
        return contexts<=fr<=contexts*(3+4*k)
    @staticmethod
    def read_models(data,k,contexts):
        return unpack_models(data,k,contexts)


def replace_model(wire,mode,data,raw_length):
    fields=list(w.HEAD.unpack_from(wire));old_length=fields[7]
    fields[4]=mode;fields[7]=len(data);fields[8]=raw_length
    return w.HEAD.pack(*fields)+data+wire[w.HEAD.size+old_length:]


def compact(wire,expected):
    v=w.View(wire,expected);mode,data,raw,modes=pack_models(v.models)
    result=replace_model(wire,mode,data,len(raw))
    if len(result)>MAX:return None
    other=View(result,expected)
    require(other.models==v.models and other.keys==v.keys and other.stream==v.stream and other.index==v.index,'model transform mismatch')
    return result,dict(old_model_bytes=w.HEAD.unpack_from(wire)[7],model_bytes=len(data),model_modes=modes,
                       raw_model_bytes=len(raw),saved_bytes=len(wire)-len(result),stride=v.stride)


def decode(wire,expected):
    v=View(wire,expected);raw=bytearray()
    for s,_ in w.replay(v.stream,v.rows,v.models,v.stride):
        key=v.keys[s];n=len(key)-4;require(len(raw)+8+n<=expected,'inverse budget')
        raw+=key[:4]+w.U32.pack(n)+key[4:]
    require(len(raw)==expected,'inverse extent');v.verify(hashlib.sha256(raw).digest())
    return bytes(raw)


def candidates(raw,strides=STRIDES):
    result=[];digest=hashlib.sha256(raw).digest()
    for parent,info in w.candidates(raw,strides):
        item=compact(parent,len(raw))
        if item is None or len(item[0])>=len(parent):continue
        wire,meta=item;View(wire,len(raw)).verify(digest)
        require(decode(wire,len(raw))==raw,'compact context inverse')
        result.append((wire,dict(info,compact_models=meta,payload_bytes=len(wire),model_bytes=meta['model_bytes'])))
    return result
