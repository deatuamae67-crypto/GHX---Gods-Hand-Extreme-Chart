"""Research tag 42: indexed binary rANS with bounded ordinal lookup.

A single continuous symbol stream; checkpoints store decoder state,
not notes or multiplicities. Only stored entropy bodies are used so
no outer byte layer needs expansion before lookup. Not production GHX.
"""
import struct
import binary_symbol_entropy_research as binary
import record_dictionary_research as base

TAG=42
MAX=base.MAX
L=binary.L
STRIDES=(256,1024,4096)
HEADER=struct.Struct("<II") # stride, exact tag-40 body size
POINT=struct.Struct("<IIB") # state, stream byte offset, preceding symbol
check=base.check

def step(stream,pos,state,prev,p,f,ctx):
    scale=1<<p;slot=state&(scale-1);zero=f[prev if ctx else 0]
    bit=int(slot>=zero);freq,start=(zero,0) if not bit else (scale-zero,zero)
    state=freq*(state>>p)+slot-start
    while state<L:
        check(pos<len(stream),"truncated indexed entropy")
        state=(state<<8)|stream[pos];pos+=1
    return pos,state,bit

def checkpoints(stream,rows,p,f,ctx,stride):
    state=int.from_bytes(stream[:4],"little");pos=4;prev=0;out=bytearray()
    check(len(stream)>=4 and L<=state<L*256,"invalid initial state")
    for i in range(rows):
        if i and i%stride==0:out.extend(POINT.pack(state,pos,prev))
        pos,state,prev=step(stream,pos,state,prev,p,f,ctx)
    check(state==L and pos==len(stream),"indexed entropy termination")
    return bytes(out)

class View:
    """Parse bounded metadata; trust ordinal results only after verify().

    A lookup reads a fixed-size checkpoint and executes at most stride
    symbol transitions. No expansion of the note sequence or byte codec.
    """
    def __init__(self,wire,expected):
        check(type(expected) is int and 0<expected<=MAX and HEADER.size<len(wire)<=MAX,"indexed extent")
        self.expected=expected
        self.stride,n=HEADER.unpack_from(wire)
        check(self.stride in STRIDES and 0<n<=len(wire)-HEADER.size,"indexed header")
        self.body=wire[HEADER.size:HEADER.size+n]
        self.p,self.ctx,self.rows,self.f,self.keys,self.stream=binary.parse_body(self.body,expected)
        check(len(self.stream)>=4,"short entropy state")
        self.index=wire[HEADER.size+n:]
        check(len(self.index)==((self.rows-1)//self.stride)*POINT.size,"indexed table extent")
        self.initial=int.from_bytes(self.stream[:4],"little")
        check(L<=self.initial<L*256,"invalid indexed initial state")
        self.verified=False
    def verify(self):
        # Independent tag-40 inverse validates every note and canonical
        # model; a second traversal validates each stored checkpoint.
        raw=binary.decode_independent(binary.OUTER.pack(0,len(self.body))+self.body,self.expected)
        check(checkpoints(self.stream,self.rows,self.p,self.f,self.ctx,self.stride)==self.index,
              "indexed checkpoints differ from sequential states")
        self.verified=True
        return raw
    def record_at(self,i):
        check(self.verified,"indexed view not verified")
        if type(i) is not int or not 0<=i<self.rows:raise IndexError("note ordinal")
        page,local=divmod(i,self.stride)
        if page:state,pos,prev=POINT.unpack_from(self.index,(page-1)*POINT.size)
        else:state,pos,prev=self.initial,4,0
        for _ in range(local+1):
            pos,state,prev=step(self.stream,pos,state,prev,self.p,self.f,self.ctx)
        key=self.keys[prev]
        return int.from_bytes(key[:4],"little"),key[4:]

def decode(wire,expected):
    return View(wire,expected).verify()

def candidates(raw,strides=STRIDES):
    strides=tuple(strides)
    check(bool(strides) and len(set(strides))==len(strides) and all(s in STRIDES for s in strides),"invalid stride search")
    result=[]
    for wire,info in binary.candidates(raw):
        if info["outer_codec"]!=0:continue
        body=wire[binary.OUTER.size:]
        p,ctx,rows,f,keys,stream=binary.parse_body(body,len(raw))
        for stride in strides:
            idx=checkpoints(stream,rows,p,f,ctx,stride)
            payload=HEADER.pack(stride,len(body))+body+idx
            if len(payload)>MAX or len(body)+binary.OUTER.size>MAX:continue
            view=View(payload,len(raw));check(view.verify()==raw,"indexed inverse mismatch")
            result.append((payload,dict(info,checkpoint_stride=stride,checkpoint_bytes=len(idx),
                max_symbol_steps=stride,body_bytes=len(body),indexed_payload_bytes=len(payload))))
    return result
