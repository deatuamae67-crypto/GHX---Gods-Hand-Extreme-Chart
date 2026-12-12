"""Tag 53: small-alphabet sparse rANS with compact models and checkpoints.

Each original record is processed by one entropy transition. Probability
metadata and checkpoint constants are not note multiplicity instructions.
"""
import hashlib
import wide_context_entropy_research as w
import compact_context_models_research as c

TAG=53
MAX=w.MAX
STRIDES=w.STRIDES
ORDERS=(0,1,2,3)
require=w.require


def encode_column(values):
    values=tuple(values);require(bool(values),'empty column')
    options=[]
    for minimum in (0,min(values)):
        residual=[v-minimum for v in values];width=max(residual).bit_length()
        require(width<=32,'column width')
        head=bytes((width|(128 if minimum else 0),))+(w.U32.pack(minimum) if minimum else b'')
        options.append(head+c.pack(residual,width))
    return min(options,key=lambda b:(len(b),b))


class Column:
    def __init__(self,data,pos,count,limit):
        require(0<count<=MAX//9 and pos<len(data),'column extent')
        flag=data[pos];pos+=1;self.width=flag&127
        require(self.width<=32,'column width');self.minimum=0
        if flag&128:
            require(pos+4<=len(data),'column minimum')
            self.minimum=w.U32.unpack_from(data,pos)[0];pos+=4
            require(0<self.minimum<=limit,'column minimum range')
        bits=count*self.width;n=(bits+7)//8
        require(n<=len(data)-pos,'column data extent')
        self.data=data[pos:pos+n];self.end=pos+n;self.count=count;self.limit=limit
        if bits%8:require(self.data[-1]>>(bits%8)==0,'column padding')
    def at(self,i):
        require(type(i) is int and 0<=i<self.count,'column ordinal')
        byte,shift=divmod(i*self.width,8);n=(shift+self.width+7)//8
        value=(int.from_bytes(self.data[byte:byte+n],'little')>>shift)&((1<<self.width)-1)
        value+=self.minimum;require(value<=self.limit,'column value range');return value


class View(w.View):
    def __init__(self,wire,expected):
        require(type(expected) is int and 0<expected<=MAX and w.HEAD.size<=len(wire)<=MAX,'frame extent')
        wire=bytes(wire);self.expected=expected
        stride,rows,k,order,fm,dm,reserved,fn,fr,dn,dr,sn=w.HEAD.unpack_from(wire)
        require(stride in STRIDES and order in ORDERS and reserved==0 and 2<=k<=256 and k<=rows<=expected//9,'small sparse header')
        contexts=1<<(2*order);self.mask=contexts-1;self.stride=stride;self.rows=rows;self.k=k
        self.count=(rows-1)//stride
        require(fm in (0,1) and dm in (0,1) and contexts<=fr<=contexts*(3+4*k) and 0<fn<=fr and 9*k<=dr<=expected and 0<dn<=dr and sn>=4,'component extent')
        require(w.HEAD.size+fn+dn+sn<=len(wire),'frame size')
        pos=w.HEAD.size;data=wire[pos:pos+fn];pos+=fn
        data=w.inflate(data,fr) if fm else data;require(len(data)==fr,'model size')
        self.models=c.unpack_models(data,k,contexts,small=True);self.starts=[w.starts_for(f) for f in self.models]
        data=wire[pos:pos+dn];pos+=dn;data=w.inflate(data,dr) if dm else data
        require(len(data)==dr,'dictionary size');self.keys=[];seen=set();at=0
        for _ in range(k):
            require(at+4<=dr,'key length');n=w.U32.unpack_from(data,at)[0];at+=4
            require(4<n<=w.NOTE+4 and n<=dr-at,'key extent');key=data[at:at+n];at+=n
            require(key not in seen,'duplicate key');seen.add(key);self.keys.append(key)
        require(at==dr,'trailing dictionary')
        self.stream=wire[pos:pos+sn];self.index=wire[pos+sn:];self.columns=[];pos=0
        if self.count:
            for limit in (w.L*256-1,len(self.stream)-4,self.mask):
                col=Column(self.index,pos,self.count,limit);self.columns.append(col);pos=col.end
        require(pos==len(self.index),'checkpoint extent')
        self.initial=w.U32.unpack_from(self.stream)[0];require(w.L<=self.initial<w.L*256,'initial state')
        # Dense byte tables: at most 64*65536 bytes, shared for identical models.
        cache={};self.slots=[]
        for f in self.models:
            if f not in cache:cache[f]=b''.join(bytes((s,))*v for s,v in enumerate(f) if v)
            self.slots.append(cache[f])
        self.verified=False
    def point(self,j):
        require(type(j) is int and 0<=j<self.count,'checkpoint ordinal')
        x=self.columns[0].at(j);pos=4+self.columns[1].at(j);h=self.columns[2].at(j)
        require(w.L<=x<w.L*256,'checkpoint state');return x,pos,h


def decode(wire,expected):
    v=View(wire,expected);out=bytearray()
    for s,_ in w.replay(v.stream,v.rows,v.models,v.stride):
        key=v.keys[s];n=len(key)-4;require(len(out)+8+n<=expected,'inverse budget')
        out+=key[:4]+w.U32.pack(n)+key[4:]
    require(len(out)==expected,'inverse extent');v.verify(hashlib.sha256(out).digest());return bytes(out)


def candidates(raw,strides=STRIDES):
    require(0<len(raw)<=MAX,'source extent');strides=tuple(strides)
    require(bool(strides) and len(set(strides))==len(strides) and all(s in STRIDES for s in strides),'stride search')
    pos=0;keys=[];lookup={};ids=bytearray()
    while pos<len(raw):
        require(len(raw)-pos>=8,'short record');section,n=w.REC.unpack_from(raw,pos);pos+=8
        require(0<n<=w.NOTE and n<=len(raw)-pos,'note extent');key=w.U32.pack(section)+raw[pos:pos+n];pos+=n
        if key not in lookup:
            if len(keys)==256:return []
            lookup[key]=len(keys);keys.append(key)
        ids.append(lookup[key])
    k=len(keys)
    if k<2:return []
    dictionary=b''.join(w.U32.pack(len(key))+key for key in keys);dm,d=w.stored(dictionary)
    digest=hashlib.sha256(raw).digest();result=[]
    for order in ORDERS:
        models,h=w.train(ids,k,order);fm,f,plain,modes=c.pack_models(models,small=True)
        stream=w.encode_ids(ids,h,models)
        for stride in strides:
            points=[point for _,point in w.replay(stream,len(ids),models,stride) if point is not None]
            index=b''
            if points:
                states,offsets,contexts=zip(*points)
                index=encode_column(states)+encode_column([v-4 for v in offsets])+encode_column(contexts)
            wire=w.HEAD.pack(stride,len(ids),k,order,fm,dm,0,len(f),len(plain),len(d),len(dictionary),len(stream))+f+d+stream+index
            if len(wire)>MAX:continue
            v=View(wire,len(raw));v.verify(digest);require(decode(wire,len(raw))==raw,'inverse mismatch')
            result.append((wire,dict(order=order,contexts=len(models),stride=stride,rows=len(ids),distinct=k,
                model_bytes=len(f),dictionary_bytes=len(d),stream_bytes=len(stream),checkpoint_bytes=len(index),payload_bytes=len(wire))))
    return result
