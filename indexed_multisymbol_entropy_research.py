"""Research tag 45: adaptive checkpoints for 3..256 exact record symbols.
One continuous rANS stream, one coding transition per original note.
No production dispatch, multiplicities or procedural note generation.
"""
import bisect
import hashlib
import multisymbol_entropy_research as multi
import adaptive_entropy_index_research as adaptive
import indexed_binary_entropy_research as indexed
import record_dictionary_research as base

TAG=45
MAX=base.MAX
L=multi.L
STRIDES=indexed.STRIDES
HEADER=indexed.HEADER
check=base.check

def slots_for(models):
    # Dense lookup bounded by 4 * 65536 bytes.
    return tuple(b"".join(bytes((s,))*f for s,f in enumerate(model)) for model in models)

def step(stream,pos,state,prev,p,models,starts,slots):
    m=prev%len(models);slot=state&((1<<p)-1);symbol=slots[m][slot]
    state=models[m][symbol]*(state>>p)+slot-starts[m][symbol]
    while state<L:
        check(pos<len(stream),"truncated multialphabet stream")
        state=(state<<8)|stream[pos];pos+=1
    return pos,state,symbol

def replay(stream,rows,p,models,stride):
    # Independent checkpoint generator: cumulative binary search rather
    # than the dense slot tables used for queries.
    state=int.from_bytes(stream[:4],"little");pos=4;prev=0
    check(len(stream)>=4 and L<=state<L*256,"initial entropy state")
    starts=[multi.cumulative(f) for f in models]
    for i in range(rows):
        if i and i%stride==0:yield state,pos,prev%len(models)
        m=prev%len(models);slot=state&((1<<p)-1)
        symbol=bisect.bisect_right(starts[m],slot)-1
        state=models[m][symbol]*(state>>p)+slot-starts[m][symbol]
        while state<L:
            check(pos<len(stream),"short checkpoint replay")
            state=(state<<8)|stream[pos];pos+=1
        prev=symbol
    check(state==L and pos==len(stream),"checkpoint replay termination")

class View:
    """Immutable bounded payload, exact checkpoint validation before queries."""
    def __init__(self,wire,expected):
        check(type(expected) is int and 0<expected<=MAX and HEADER.size<len(wire)<=MAX,"indexed multialphabet extent")
        wire=bytes(wire);self.expected=expected
        self.stride,n=HEADER.unpack_from(wire)
        check(self.stride in STRIDES and 0<n<=len(wire)-HEADER.size,"indexed multialphabet header")
        self.body=wire[HEADER.size:HEADER.size+n]
        self.p,self.rows,self.models,self.keys,self.stream=multi.parse_body(self.body,expected)
        self.starts=tuple(multi.cumulative(f) for f in self.models)
        self.slots=slots_for(self.models)
        self.initial=int.from_bytes(self.stream[:4],"little")
        check(L<=self.initial<L*256,"initial entropy state")
        self.count=(self.rows-1)//self.stride
        self.index=wire[HEADER.size+n:];pos=0;self.columns=[]
        if self.count:
            limits=[L*256-1,len(self.stream)-4]
            if len(self.models)>1:limits.append(len(self.models)-1)
            for limit in limits:
                column=adaptive.Column(self.index,pos,self.count,limit)
                self.columns.append(column);pos=column.end
        check(pos==len(self.index),"trailing multialphabet index")
        self.verified=False
    def point(self,j):
        check(type(j) is int and 0<=j<self.count,"checkpoint ordinal")
        state=self.columns[0].at(j);pos=4+self.columns[1].at(j)
        context=self.columns[2].at(j) if len(self.models)>1 else 0
        check(L<=state<L*256 and 4<=pos<=len(self.stream),"checkpoint state extent")
        return state,pos,context
    def verify(self,expected_digest=None):
        """Streaming exact raw hash, no materialized note array."""
        self.verified=False
        state=self.initial;pos=4;prev=0;seen=set();size=0
        counts=[[0]*len(self.keys) for _ in self.models]
        h=hashlib.sha256()
        for i in range(self.rows):
            if i and i%self.stride==0:
                check(self.point(i//self.stride-1)==(state,pos,prev%len(self.models)),"multialphabet checkpoint mismatch")
            m=prev%len(self.models)
            pos,state,prev=step(self.stream,pos,state,prev,self.p,self.models,self.starts,self.slots)
            if prev not in seen:
                check(prev==len(seen),"noncanonical first use");seen.add(prev)
            counts[m][prev]+=1
            key=self.keys[prev];note=key[4:];size+=8+len(note)
            check(size<=self.expected,"multialphabet raw budget")
            h.update(key[:4]);h.update(base.U32.pack(len(note)));h.update(note)
        check(state==L and pos==len(self.stream) and size==self.expected and len(seen)==len(self.keys),"multialphabet termination")
        check(tuple(multi.normalize(c,self.p) for c in counts)==self.models,"noncanonical model")
        digest=h.digest()
        if expected_digest is not None:check(digest==expected_digest,"multialphabet raw digest")
        self.verified=True
        return digest
    def record_at(self,i):
        check(self.verified,"unverified multialphabet view")
        if type(i) is not int or not 0<=i<self.rows:raise IndexError("note ordinal")
        page,local=divmod(i,self.stride)
        state,pos,prev=self.point(page-1) if page else (self.initial,4,0)
        for _ in range(local+1):
            pos,state,prev=step(self.stream,pos,state,prev,self.p,self.models,self.starts,self.slots)
        key=self.keys[prev]
        return int.from_bytes(key[:4],"little"),key[4:]

def decode(wire,expected):
    view=View(wire,expected)
    raw=multi.decode_independent(multi.OUTER.pack(0,len(view.body))+view.body,expected)
    check(view.verify(hashlib.sha256(raw).digest())==hashlib.sha256(raw).digest(),"multialphabet inverse mismatch")
    return raw

def candidates(raw,strides=STRIDES):
    strides=tuple(strides)
    check(bool(strides) and len(set(strides))==len(strides) and all(s in STRIDES for s in strides),"invalid stride search")
    digest=hashlib.sha256(raw).digest();result=[]
    for wire,info in multi.candidates(raw):
        if info["outer_codec"]!=0:continue
        body=wire[multi.OUTER.size:]
        p,rows,models,keys,stream=multi.parse_body(body,len(raw))
        for stride in strides:
            points=list(replay(stream,rows,p,models,stride));index=b""
            if points:
                states,offsets,contexts=zip(*points)
                index=adaptive.encode_column(states,L*256-1)+adaptive.encode_column([v-4 for v in offsets],len(stream)-4)
                if len(models)>1:index+=adaptive.encode_column(contexts,len(models)-1)
            payload=HEADER.pack(stride,len(body))+body+index
            if len(payload)>MAX or len(body)+multi.OUTER.size>MAX:continue
            view=View(payload,len(raw));view.verify(digest)
            check(decode(payload,len(raw))==raw,"indexed multialphabet inverse mismatch")
            result.append((payload,dict(info,checkpoint_stride=stride,checkpoint_count=len(points),
                checkpoint_bytes=len(index),max_symbol_steps=stride,indexed_payload_bytes=len(payload),
                context_bits=(len(models)-1).bit_length())))
    return result
