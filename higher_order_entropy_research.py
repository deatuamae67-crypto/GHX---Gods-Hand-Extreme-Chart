"""Tag 48 research: bounded higher-order contextual rANS.

One transition per exact record, without run counts or note generation.
History is a rolling base-4 context of the last 2 or 3 symbol IDs modulo 4.
All model, dictionary and checkpoint bytes are counted.
"""
import bisect
import hashlib
import struct
import record_dictionary_research as base
import multisymbol_entropy_research as multi
import compact_frequency_entropy_research as frequency
import compact_dictionary_entropy_research as dictionary
import adaptive_entropy_index_research as adaptive

TAG=48
MAX=base.MAX
L=multi.L
HEADER=struct.Struct("<II")
MODEL=struct.Struct("<BBIH") # precision, order, record count, alphabet size
STRIDES=(256,1024,4096)
CONFIGS=((12,2),(16,2),(12,3))
check=base.check

def histories(ids,order):
    mask=(1<<(2*order))-1;history=0
    out=bytearray()
    for symbol in ids:
        out.append(history)
        history=((history<<2)|(symbol&3))&mask
    return out

def train(ids,k,p,order):
    h=histories(ids,order);counts=[[0]*k for _ in range(1<<(2*order))]
    for m,s in zip(h,ids):counts[m][s]+=1
    return tuple(multi.normalize(c,p) for c in counts),h

def encode_ids(ids,h,p,models):
    scale=1<<p;state=L;out=bytearray()
    starts=[multi.cumulative(f) for f in models]
    for i in range(len(ids)-1,-1,-1):
        m,s=h[i],ids[i];f=models[m][s]
        threshold=((L>>p)<<8)*f
        while state>=threshold:out.append(state&255);state>>=8
        state=(state//f)*scale+state%f+starts[m][s]
    return state.to_bytes(4,"little")+bytes(reversed(out))

def replay(stream,rows,p,order,models,stride):
    """Independent sequential inverse: binary search, not dense lookup."""
    check(len(stream)>=4,"short higher-order stream")
    state=int.from_bytes(stream[:4],"little");pos=4;history=0
    check(L<=state<L*256,"initial state")
    starts=[multi.cumulative(f) for f in models];mask=len(models)-1;scale=1<<p
    for i in range(rows):
        point=(state,pos,history) if i and i%stride==0 else None
        quotient,slot=divmod(state,scale)
        symbol=bisect.bisect_right(starts[history],slot)-1
        state=quotient*models[history][symbol]+slot-starts[history][symbol]
        while state<L:
            check(pos<len(stream),"short higher-order renormalization")
            state=state*256+stream[pos];pos+=1
        history=((history<<2)|(symbol&3))&mask
        yield symbol,point
    check(state==L and pos==len(stream),"higher-order termination")

class View:
    def __init__(self,wire,expected):
        check(type(expected) is int and 0<expected<=MAX and HEADER.size<len(wire)<=MAX,"higher-order extent")
        wire=bytes(wire);self.expected=expected
        self.stride,n=HEADER.unpack_from(wire)
        check(self.stride in STRIDES and MODEL.size<=n<=len(wire)-HEADER.size,"higher-order frame")
        body=wire[HEADER.size:HEADER.size+n];index=wire[HEADER.size+n:]
        self.p,self.order,self.rows,k=MODEL.unpack_from(body)
        check((self.p,self.order) in CONFIGS and 3<=k<=256 and k<=self.rows<=expected//9,"higher-order model")
        self.contexts=1<<(2*self.order);self.mask=self.contexts-1
        pos=MODEL.size;models=[];previous=None
        for _ in range(self.contexts):
            previous,pos=frequency.unpack_model(body,pos,k,self.p,previous);models.append(previous)
        self.model_bytes=pos-MODEL.size
        raw,end=dictionary.unpack_dictionary(body,pos,k,expected)
        self.dictionary_bytes=end-pos
        self.keys,last=dictionary.raw_keys(raw,0,k,len(raw))
        check(last==len(raw),"dictionary extent")
        self.models=tuple(models);self.stream=body[end:]
        check(len(self.stream)>=4,"short higher-order state")
        self.initial=int.from_bytes(self.stream[:4],"little")
        check(L<=self.initial<L*256,"initial higher-order state")
        # Configurations cap dense symbol table storage at 1 MiB.
        self.slots=tuple(b"".join(bytes((s,))*f for s,f in enumerate(m)) for m in models)
        self.starts=tuple(multi.cumulative(m) for m in models)
        self.count=(self.rows-1)//self.stride
        self.columns=[];pos=0
        if self.count:
            for limit in (L*256-1,len(self.stream)-4,self.mask):
                column=adaptive.Column(index,pos,self.count,limit)
                self.columns.append(column);pos=column.end
        check(pos==len(index),"trailing higher-order checkpoints")
        self.index_bytes=len(index);self.verified=False
    def point(self,j):
        check(type(j) is int and 0<=j<self.count,"checkpoint ordinal")
        state=self.columns[0].at(j);pos=4+self.columns[1].at(j);history=self.columns[2].at(j)
        check(L<=state<L*256 and 4<=pos<=len(self.stream),"checkpoint state")
        return state,pos,history
    def step(self,state,pos,history):
        slot=state&((1<<self.p)-1);symbol=self.slots[history][slot]
        state=self.models[history][symbol]*(state>>self.p)+slot-self.starts[history][symbol]
        while state<L:
            check(pos<len(self.stream),"truncated higher-order stream")
            state=(state<<8)|self.stream[pos];pos+=1
        history=((history<<2)|(symbol&3))&self.mask
        return state,pos,history,symbol
    def verify(self,expected_digest=None):
        self.verified=False
        state=self.initial;pos=4;history=0;size=0;seen=set()
        counts=[[0]*len(self.keys) for _ in self.models];digest=hashlib.sha256()
        for i in range(self.rows):
            if i and i%self.stride==0:
                check(self.point(i//self.stride-1)==(state,pos,history),"higher-order checkpoint mismatch")
            m=history
            state,pos,history,symbol=self.step(state,pos,history)
            if symbol not in seen:
                check(symbol==len(seen),"noncanonical symbol order");seen.add(symbol)
            counts[m][symbol]+=1;key=self.keys[symbol];n=len(key)-4
            size+=8+n;check(size<=self.expected,"higher-order raw budget")
            digest.update(key[:4]);digest.update(base.U32.pack(n));digest.update(key[4:])
        check(state==L and pos==len(self.stream) and size==self.expected and len(seen)==len(self.keys),"higher-order extent")
        check(tuple(multi.normalize(c,self.p) for c in counts)==self.models,"higher-order model normalization")
        value=digest.digest()
        if expected_digest is not None:check(value==expected_digest,"higher-order raw digest")
        self.verified=True
        return value
    def record_at(self,i):
        check(self.verified,"unverified higher-order view")
        if type(i) is not int or not 0<=i<self.rows:raise IndexError("note ordinal")
        page,local=divmod(i,self.stride)
        state,pos,history=self.point(page-1) if page else (self.initial,4,0)
        for _ in range(local+1):state,pos,history,symbol=self.step(state,pos,history)
        key=self.keys[symbol]
        return int.from_bytes(key[:4],"little"),key[4:]

def decode(wire,expected):
    view=View(wire,expected);raw=bytearray()
    for symbol,point in replay(view.stream,view.rows,view.p,view.order,view.models,view.stride):
        key=view.keys[symbol];n=len(key)-4
        check(len(raw)+8+n<=expected,"higher-order inverse budget")
        raw+=key[:4]+base.U32.pack(n)+key[4:]
    check(len(raw)==expected,"higher-order inverse extent")
    view.verify(hashlib.sha256(raw).digest())
    return bytes(raw)

def candidates(raw,strides=STRIDES):
    check(0<len(raw)<=MAX,"higher-order source extent")
    strides=tuple(strides)
    check(bool(strides) and len(set(strides))==len(strides) and all(s in STRIDES for s in strides),"higher-order stride search")
    keys=[];lookup={};ids=bytearray()
    for section,note in base.records(raw):
        key=base.U32.pack(section)+note
        if key not in lookup:
            if len(keys)==256:return []
            lookup[key]=len(keys);keys.append(key)
        ids.append(lookup[key])
    k=len(keys)
    if k<3:return []
    table=dictionary.pack_dictionary(keys);digest=hashlib.sha256(raw).digest();result=[]
    for p,order in CONFIGS:
        models,h=train(ids,k,p,order);stream=encode_ids(ids,h,p,models)
        packed=[];previous=None
        for model in models:
            packed.append(frequency.pack_model(model,p,previous));previous=model
        body=MODEL.pack(p,order,len(ids),k)+b"".join(packed)+table+stream
        if len(body)>MAX:continue
        for stride in strides:
            points=[point for _,point in replay(stream,len(ids),p,order,models,stride) if point is not None]
            index=b""
            if points:
                states,offsets,contexts=zip(*points)
                index=adaptive.encode_column(states,L*256-1)+adaptive.encode_column([v-4 for v in offsets],len(stream)-4)
                index+=adaptive.encode_column(contexts,len(models)-1)
            wire=HEADER.pack(stride,len(body))+body+index
            if len(wire)>MAX:continue
            view=View(wire,len(raw));view.verify(digest)
            check(decode(wire,len(raw))==raw,"higher-order inverse mismatch")
            result.append((wire,dict(order=order,precision=p,contexts=len(models),rows=len(ids),distinct=k,
                stride=stride,model_bytes=view.model_bytes,dictionary_bytes=view.dictionary_bytes,
                entropy_stream_bytes=len(stream),checkpoint_bytes=len(index),payload_bytes=len(wire))))
    return result
