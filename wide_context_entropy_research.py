"""Tag 51: indexed sparse-context rANS for 257..4096 exact record keys."""
from array import array
import bisect
import hashlib
import struct
import zlib

TAG=51
MAX=8<<20
NOTE=1<<20
L=1<<23
P=16
SCALE=1<<P
STRIDES=(256,1024,4096)
ORDERS=(1,2)
HEAD=struct.Struct('<IIHBBBBIIIII')
REC=struct.Struct('<II')
U16=struct.Struct('<H')
U32=struct.Struct('<I')
PAIR=struct.Struct('<HH')


def require(ok,message):
    if not ok: raise ValueError(message)


def inflate(data,n):
    require(0<n<=MAX,'inflate budget')
    d=zlib.decompressobj()
    try: out=d.decompress(data,n+1)
    except zlib.error as exc: raise ValueError('bad DEFLATE') from exc
    require(len(out)==n and d.eof and not d.unused_data and not d.unconsumed_tail,'inflate extent')
    return out


def normalize(counts):
    active=[(i,c) for i,c in enumerate(counts) if c]
    result=[0]*len(counts)
    if not active:return tuple(result)
    n=sum(c for _,c in active);remaining=SCALE-len(active)
    parts=[(i,*divmod(c*remaining,n)) for i,c in active]
    for i,q,r in parts:result[i]=1+q
    for i,q,r in sorted(parts,key=lambda t:(-t[2],t[0]))[:SCALE-sum(result)]:result[i]+=1
    return tuple(result)


def starts_for(f):
    out=[0]
    for v in f:out.append(out[-1]+v)
    return out


def histories(ids,order):
    h=0;mask=(1<<(2*order))-1;out=bytearray()
    for s in ids:out.append(h);h=((h<<2)|(s&3))&mask
    return out


def train(ids,k,order):
    h=histories(ids,order);counts=[[0]*k for _ in range(1<<(2*order))]
    for m,s in zip(h,ids):counts[m][s]+=1
    return tuple(normalize(c) for c in counts),h


def pack_models(models):
    out=bytearray()
    for f in models:
        pairs=[(s,v-1) for s,v in enumerate(f) if v]
        out+=U16.pack(len(pairs))
        for pair in pairs:out+=PAIR.pack(*pair)
    return bytes(out)


def unpack_models(data,k,contexts):
    pos=0;models=[]
    for _ in range(contexts):
        require(pos+2<=len(data),'model count extent');n=U16.unpack_from(data,pos)[0];pos+=2
        require(n<=k and 4*n<=len(data)-pos,'model entries extent')
        f=[0]*k;last=-1
        for _ in range(n):
            s,v=PAIR.unpack_from(data,pos);pos+=4
            require(last<s<k,'model symbol order');f[s]=v+1;last=s
        require(sum(f)==(SCALE if n else 0),'model normalization');models.append(tuple(f))
    require(pos==len(data),'trailing model bytes')
    return tuple(models)


def stored(raw):
    z=zlib.compress(raw,9)
    return (1,z) if len(z)<len(raw) else (0,raw)


def encode_ids(ids,h,models):
    x=L;out=bytearray();starts=[starts_for(f) for f in models]
    for i in range(len(ids)-1,-1,-1):
        m,s=h[i],ids[i];v=models[m][s]
        while x>=((L>>P)<<8)*v:out.append(x&255);x>>=8
        x=(x//v)*SCALE+x%v+starts[m][s]
    return U32.pack(x)+bytes(reversed(out))


def replay(stream,rows,models,stride):
    require(len(stream)>=4,'stream extent');x=U32.unpack_from(stream)[0];pos=4;h=0
    require(L<=x<L*256,'initial state');starts=[starts_for(f) for f in models];mask=len(models)-1
    for i in range(rows):
        point=(x,pos,h) if i and i%stride==0 else None
        q,slot=divmod(x,SCALE);s=bisect.bisect_right(starts[h],slot)-1
        require(s<len(models[h]) and models[h][s]>0,'inactive context')
        x=q*models[h][s]+slot-starts[h][s]
        while x<L:
            require(pos<len(stream),'renormalization extent');x=x*256+stream[pos];pos+=1
        h=((h<<2)|(s&3))&mask
        yield s,point
    require(x==L and pos==len(stream),'terminal state')


def pack_points(points,offset_bits,order):
    width=31+offset_bits+2*order;acc=bits=0;out=bytearray()
    for x,pos,h in points:
        acc|=(x|((pos-4)<<31)|(h<<(31+offset_bits)))<<bits;bits+=width
        while bits>=8:out.append(acc&255);acc>>=8;bits-=8
    if bits:out.append(acc)
    return bytes(out)


class View:
    def __init__(self,wire,expected):
        require(type(expected) is int and 0<expected<=MAX and HEAD.size<=len(wire)<=MAX,'frame extent')
        wire=bytes(wire);self.expected=expected
        stride,rows,k,order,fm,dm,reserved,fn,fr,dn,dr,sn=HEAD.unpack_from(wire)
        require(stride in STRIDES and order in ORDERS and reserved==0 and 257<=k<=4096 and k<=rows<=expected//9,'header extent')
        contexts=1<<(2*order);self.mask=contexts-1;self.stride=stride;self.rows=rows;self.k=k
        self.offset_bits=(sn-4).bit_length();self.width=31+self.offset_bits+2*order;self.count=(rows-1)//stride
        require(fm in (0,1) and dm in (0,1) and self.model_extent(fr,k,contexts) and 0<fn<=fr and 9*k<=dr<=expected and 0<dn<=dr and sn>=4,'component extent')
        require(HEAD.size+fn+dn+sn+(self.width*self.count+7)//8==len(wire),'frame size')
        pos=HEAD.size;data=wire[pos:pos+fn];pos+=fn
        data=inflate(data,fr) if fm else data;require(len(data)==fr,'model size')
        self.models=self.read_models(data,k,contexts);self.starts=[starts_for(f) for f in self.models]
        data=wire[pos:pos+dn];pos+=dn;data=inflate(data,dr) if dm else data
        require(len(data)==dr,'dictionary size');self.keys=[];seen=set();at=0
        for _ in range(k):
            require(at+4<=dr,'key length');n=U32.unpack_from(data,at)[0];at+=4
            require(4<n<=NOTE+4 and n<=dr-at,'key extent');key=data[at:at+n];at+=n
            require(key not in seen,'duplicate key');seen.add(key);self.keys.append(key)
        require(at==dr,'trailing dictionary')
        self.stream=wire[pos:pos+sn];self.index=wire[pos+sn:]
        bits=self.width*self.count
        if bits%8:require(self.index[-1]>>(bits%8)==0,'index padding')
        self.initial=U32.unpack_from(self.stream)[0];require(L<=self.initial<L*256,'initial state')
        self.slots=[]
        for f in self.models:
            table=array('H')
            for s,v in enumerate(f):
                if v:table.extend(array('H',[s])*v)
            self.slots.append(table)
        self.verified=False
    @staticmethod
    def model_extent(fr,k,contexts):
        return 2*contexts<=fr<=contexts*(2+4*k)
    @staticmethod
    def read_models(data,k,contexts):
        return unpack_models(data,k,contexts)
    def point(self,j):
        require(type(j) is int and 0<=j<self.count,'checkpoint ordinal')
        byte,shift=divmod(j*self.width,8);n=(shift+self.width+7)//8
        value=(int.from_bytes(self.index[byte:byte+n],'little')>>shift)&((1<<self.width)-1)
        x=value&((1<<31)-1);pos=4+((value>>31)&((1<<self.offset_bits)-1));h=value>>(31+self.offset_bits)
        require(L<=x<L*256 and 4<=pos<=len(self.stream) and h<=self.mask,'checkpoint bounds')
        return x,pos,h
    def step(self,x,pos,h):
        slot=x&(SCALE-1);require(bool(self.slots[h]),'inactive context');s=self.slots[h][slot]
        x=self.models[h][s]*(x>>P)+slot-self.starts[h][s]
        while x<L:
            require(pos<len(self.stream),'short stream');x=(x<<8)|self.stream[pos];pos+=1
        return x,pos,((h<<2)|(s&3))&self.mask,s
    def verify(self,digest=None):
        self.verified=False;x=self.initial;pos=4;h=0;size=0;seen=set();sha=hashlib.sha256()
        counts=[[0]*self.k for _ in self.models]
        for i in range(self.rows):
            if i and i%self.stride==0:require(self.point(i//self.stride-1)==(x,pos,h),'checkpoint mismatch')
            m=h;x,pos,h,s=self.step(x,pos,h);counts[m][s]+=1
            if s not in seen:require(s==len(seen),'first-use order');seen.add(s)
            key=self.keys[s];n=len(key)-4;size+=8+n;require(size<=self.expected,'raw budget')
            sha.update(key[:4]);sha.update(U32.pack(n));sha.update(key[4:])
        require(x==L and pos==len(self.stream) and size==self.expected and len(seen)==self.k,'raw termination')
        require(tuple(normalize(c) for c in counts)==self.models,'canonical models')
        result=sha.digest()
        if digest is not None:require(result==digest,'raw digest')
        self.verified=True;return result
    def record_at(self,i):
        require(self.verified,'unverified view')
        if type(i) is not int or not 0<=i<self.rows:raise IndexError('ordinal')
        page,local=divmod(i,self.stride);x,pos,h=self.point(page-1) if page else (self.initial,4,0)
        for _ in range(local+1):x,pos,h,s=self.step(x,pos,h)
        key=self.keys[s];return U32.unpack_from(key)[0],key[4:]


def decode(wire,expected):
    v=View(wire,expected);out=bytearray()
    for s,_ in replay(v.stream,v.rows,v.models,v.stride):
        key=v.keys[s];n=len(key)-4;require(len(out)+8+n<=expected,'inverse budget')
        out+=key[:4]+U32.pack(n)+key[4:]
    require(len(out)==expected,'inverse size');v.verify(hashlib.sha256(out).digest());return bytes(out)


def candidates(raw,strides=STRIDES):
    require(0<len(raw)<=MAX,'source extent');strides=tuple(strides)
    require(bool(strides) and len(set(strides))==len(strides) and all(s in STRIDES for s in strides),'stride search')
    pos=0;keys=[];lookup={};ids=array('H')
    while pos<len(raw):
        require(len(raw)-pos>=8,'short record');section,n=REC.unpack_from(raw,pos);pos+=8
        require(0<n<=NOTE and n<=len(raw)-pos,'note extent');key=U32.pack(section)+raw[pos:pos+n];pos+=n
        if key not in lookup:
            if len(keys)==4096:return []
            lookup[key]=len(keys);keys.append(key)
        ids.append(lookup[key])
    k=len(keys)
    if k<257:return []
    dictionary=b''.join(U32.pack(len(key))+key for key in keys);dm,d=stored(dictionary)
    digest=hashlib.sha256(raw).digest();result=[]
    for order in ORDERS:
        models,h=train(ids,k,order);plain=pack_models(models);fm,f=stored(plain)
        stream=encode_ids(ids,h,models)
        for stride in strides:
            points=(point for _,point in replay(stream,len(ids),models,stride) if point is not None)
            index=pack_points(points,(len(stream)-4).bit_length(),order)
            wire=HEAD.pack(stride,len(ids),k,order,fm,dm,0,len(f),len(plain),len(d),len(dictionary),len(stream))+f+d+stream+index
            if len(wire)>MAX:continue
            v=View(wire,len(raw));v.verify(digest);require(decode(wire,len(raw))==raw,'inverse mismatch')
            result.append((wire,dict(order=order,contexts=len(models),stride=stride,rows=len(ids),distinct=k,model_bytes=len(f),dictionary_bytes=len(d),stream_bytes=len(stream),checkpoint_bytes=len(index),payload_bytes=len(wire))))
    return result
