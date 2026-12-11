"""Research tag 49: indexed order-0 rANS for 257..4096 exact record keys.
Standalone standard-library prototype; no production dispatch or note multiplicities.
"""
from array import array
import bisect
import hashlib
import struct
import zlib

TAG=49
MAX=8<<20
NOTE=1<<20
L=1<<23
P=16
SCALE=1<<P
STRIDES=(256,1024,4096)
HEAD=struct.Struct('<IIHBBIIII')
REC=struct.Struct('<II')
U32=struct.Struct('<I')
POINT=struct.Struct('<II')


def require(ok,message):
    if not ok: raise ValueError(message)


def normalize(counts):
    k=len(counts);n=sum(counts)
    require(257<=k<=4096 and n>=k and min(counts)>0,'alphabet counts')
    parts=[divmod(c*(SCALE-k),n) for c in counts]
    f=[1+q for q,r in parts]
    order=sorted(range(k),key=lambda j:(-parts[j][1],j))
    for j in order[:SCALE-sum(f)]: f[j]+=1
    return tuple(f)


def cumulative(f):
    starts=[0]
    for v in f: starts.append(starts[-1]+v)
    return starts


def inflate(data,n):
    require(0<n<=MAX,'inflate budget')
    d=zlib.decompressobj()
    try: out=d.decompress(data,n+1)
    except zlib.error as exc: raise ValueError('bad DEFLATE') from exc
    require(len(out)==n and d.eof and not d.unused_data and not d.unconsumed_tail,'inflate extent')
    return out


def pack_models(f):
    k=len(f);raw=struct.pack('<'+'H'*(k-1),*f[:-1])
    options=[(0,raw),(1,zlib.compress(raw,9))]
    if f==tuple(SCALE//k+int(j<SCALE%k) for j in range(k)): options.append((2,b''))
    return min(options,key=lambda item:(len(item[1]),item[0]))


def unpack_models(mode,data,k):
    n=2*(k-1)
    if mode==2:
        require(not data,'uniform model extent')
        return tuple(SCALE//k+int(j<SCALE%k) for j in range(k))
    require(mode in (0,1),'model mode')
    raw=inflate(data,n) if mode==1 else data
    require(len(raw)==n,'model extent')
    f=struct.unpack('<'+'H'*(k-1),raw);f=f+(SCALE-sum(f),)
    require(min(f)>0 and max(f)<SCALE,'frequency range')
    return f


def encode_ids(ids,f):
    starts=cumulative(f);x=L;out=bytearray()
    for s in reversed(ids):
        v=f[s]
        while x>=((L>>P)<<8)*v: out.append(x&255);x>>=8
        x=(x//v)*SCALE+x%v+starts[s]
    return U32.pack(x)+bytes(reversed(out))


def replay(stream,rows,f,stride):
    require(len(stream)>=4,'stream extent')
    x=U32.unpack_from(stream)[0];pos=4;starts=cumulative(f)
    require(L<=x<L*256,'initial state')
    for i in range(rows):
        point=(x,pos) if i and i%stride==0 else None
        q,slot=divmod(x,SCALE);s=bisect.bisect_right(starts,slot)-1
        x=q*f[s]+slot-starts[s]
        while x<L:
            require(pos<len(stream),'renormalization extent')
            x=x*256+stream[pos];pos+=1
        yield s,point
    require(x==L and pos==len(stream),'terminal state')


class View:
    def __init__(self,wire,expected):
        require(type(expected) is int and 0<expected<=MAX and HEAD.size<=len(wire)<=MAX,'frame extent')
        self.wire=bytes(wire);self.expected=expected
        stride,rows,k,fmode,dmode,fn,dn,dr,sn=HEAD.unpack_from(self.wire)
        require(stride in STRIDES and 257<=k<=4096 and k<=rows<=expected//9,'header extent')
        count=(rows-1)//stride
        require(fn<=2*(k-1) and 9*k<=dr<=expected and 0<dn<=dr and sn>=4 and HEAD.size+fn+dn+sn<=len(wire),'component extent')
        self.stride=stride;self.rows=rows;self.k=k;self.count=count
        pos=HEAD.size;self.f=unpack_models(fmode,self.wire[pos:pos+fn],k);pos+=fn
        data=self.wire[pos:pos+dn];pos+=dn
        require(dmode in (0,1),'dictionary mode')
        raw=inflate(data,dr) if dmode else data
        require(len(raw)==dr,'dictionary extent')
        self.keys=[];seen=set();at=0
        for _ in range(k):
            require(at+4<=dr,'short key length');n=U32.unpack_from(raw,at)[0];at+=4
            require(4<n<=NOTE+4 and n<=dr-at,'key extent')
            key=raw[at:at+n];at+=n
            require(key not in seen,'duplicate key');seen.add(key);self.keys.append(key)
        require(at==dr,'trailing dictionary bytes')
        self.stream=self.wire[pos:pos+sn];self.index=self.wire[pos+sn:]
        self._load_index()
        self.starts=cumulative(self.f);self.slots=array('H')
        for j,v in enumerate(self.f): self.slots.extend(array('H',[j])*v)
        self.initial=U32.unpack_from(self.stream)[0]
        require(L<=self.initial<L*256,'initial state');self.verified=False
    def _load_index(self):
        require(len(self.index)==POINT.size*self.count,"checkpoint extent")
    def point(self,j):
        require(type(j) is int and 0<=j<self.count,"checkpoint ordinal")
        return POINT.unpack_from(self.index,j*POINT.size)
    def step(self,x,pos):
        slot=x&(SCALE-1);s=self.slots[slot];x=self.f[s]*(x>>P)+slot-self.starts[s]
        while x<L:
            require(pos<len(self.stream),'short stream');x=(x<<8)|self.stream[pos];pos+=1
        return x,pos,s
    def verify(self,digest=None):
        self.verified=False;x=self.initial;pos=4;counts=[0]*self.k;distinct=0;size=0;h=hashlib.sha256()
        for i in range(self.rows):
            if i and i%self.stride==0:
                require(self.point(i//self.stride-1)==(x,pos),'checkpoint mismatch')
            x,pos,s=self.step(x,pos)
            if not counts[s]: require(s==distinct,'first-use order');distinct+=1
            counts[s]+=1;key=self.keys[s];n=len(key)-4;size+=8+n
            require(size<=self.expected,'raw budget');h.update(key[:4]);h.update(U32.pack(n));h.update(key[4:])
        require(x==L and pos==len(self.stream) and size==self.expected and distinct==self.k,'raw termination')
        require(normalize(counts)==self.f,'model normalization')
        result=h.digest()
        if digest is not None: require(result==digest,'raw digest')
        self.verified=True;return result
    def record_at(self,i):
        require(self.verified,'unverified view')
        if type(i) is not int or not 0<=i<self.rows: raise IndexError('ordinal')
        page,local=divmod(i,self.stride)
        x,pos=self.point(page-1) if page else (self.initial,4)
        for _ in range(local+1): x,pos,s=self.step(x,pos)
        key=self.keys[s];return U32.unpack_from(key)[0],key[4:]


def decode(wire,expected):
    v=View(wire,expected);raw=bytearray()
    for s,_ in replay(v.stream,v.rows,v.f,v.stride):
        key=v.keys[s];n=len(key)-4
        require(len(raw)+8+n<=expected,'inverse budget');raw+=key[:4]+U32.pack(n)+key[4:]
    require(len(raw)==expected,'inverse extent');v.verify(hashlib.sha256(raw).digest())
    return bytes(raw)


def candidates(raw,strides=STRIDES):
    require(0<len(raw)<=MAX,'source extent');strides=tuple(strides)
    require(bool(strides) and len(set(strides))==len(strides) and all(s in STRIDES for s in strides),'stride search')
    pos=0;keys=[];lookup={};ids=array('H');counts=[]
    while pos<len(raw):
        require(len(raw)-pos>=8,'short record');section,n=REC.unpack_from(raw,pos);pos+=8
        require(0<n<=NOTE and n<=len(raw)-pos,'note extent');key=U32.pack(section)+raw[pos:pos+n];pos+=n
        if key not in lookup:
            if len(keys)==4096:return []
            lookup[key]=len(keys);keys.append(key);counts.append(0)
        s=lookup[key];ids.append(s);counts[s]+=1
    k=len(keys)
    if k<257:return []
    f=normalize(counts);fm,model=pack_models(f);stream=encode_ids(ids,f)
    dictionary=b''.join(U32.pack(len(key))+key for key in keys);z=zlib.compress(dictionary,9)
    dm,data=(1,z) if len(z)<len(dictionary) else (0,dictionary)
    digest=hashlib.sha256(raw).digest();result=[]
    for stride in strides:
        index=b''.join(POINT.pack(*point) for _,point in replay(stream,len(ids),f,stride) if point is not None)
        wire=HEAD.pack(stride,len(ids),k,fm,dm,len(model),len(data),len(dictionary),len(stream))+model+data+stream+index
        if len(wire)>MAX:continue
        view=View(wire,len(raw));view.verify(digest);require(decode(wire,len(raw))==raw,'inverse mismatch')
        result.append((wire,dict(stride=stride,rows=len(ids),distinct=k,model_bytes=len(model),dictionary_bytes=len(data),stream_bytes=len(stream),checkpoint_bytes=len(index),payload_bytes=len(wire))))
    return result
