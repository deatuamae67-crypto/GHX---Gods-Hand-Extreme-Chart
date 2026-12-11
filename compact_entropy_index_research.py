"""Research tag 43: compact fixed-width checkpoint table over tag 40.

No production dispatch. Every note remains an individual entropy symbol.
Only the auxiliary index changes; random lookup is bounded by the stride.
"""
import indexed_binary_entropy_research as indexed
import binary_symbol_entropy_research as binary
import record_dictionary_research as base

TAG=43
MAX=base.MAX
L=binary.L
STRIDES=indexed.STRIDES
HEADER=indexed.HEADER
check=base.check

def widths(stream,ctx):
    # State < 2^31. Offset is relative to the four-byte initial state.
    # A context-zero model does not need the previous symbol.
    check(len(stream)>=4 and ctx in (0,1),"invalid checkpoint layout")
    return 31,(len(stream)-4).bit_length(),ctx

def pack_points(points,stream,ctx):
    state_bits,offset_bits,context_bits=widths(stream,ctx)
    width=state_bits+offset_bits+context_bits
    out=bytearray();acc=used=0
    check(len(points)%indexed.POINT.size==0,"invalid source checkpoint extent")
    for state,pos,prev in indexed.POINT.iter_unpack(points):
        check(L<=state<L*256 and 4<=pos<=len(stream) and prev in (0,1),"invalid checkpoint")
        value=state|((pos-4)<<state_bits)
        if ctx:value|=prev<<(state_bits+offset_bits)
        acc|=value<<used;used+=width
        while used>=8:
            out.append(acc&255);acc>>=8;used-=8
    if used:out.append(acc)
    return bytes(out)

class View:
    """Immutable bounded payload, one fixed-width index extraction per query."""
    def __init__(self,wire,expected):
        check(type(expected) is int and 0<expected<=MAX and HEADER.size<len(wire)<=MAX,"compact indexed extent")
        wire=bytes(wire);self.expected=expected
        self.stride,n=HEADER.unpack_from(wire)
        check(self.stride in STRIDES and 0<n<=len(wire)-HEADER.size,"compact indexed header")
        self.body=wire[HEADER.size:HEADER.size+n]
        self.p,self.ctx,self.rows,self.f,self.keys,self.stream=binary.parse_body(self.body,expected)
        self.index=wire[HEADER.size+n:]
        self.state_bits,self.offset_bits,self.context_bits=widths(self.stream,self.ctx)
        self.width=self.state_bits+self.offset_bits+self.context_bits
        self.count=(self.rows-1)//self.stride
        bits=self.count*self.width
        check(len(self.index)==(bits+7)//8,"compact checkpoint extent")
        if bits%8:check(self.index[-1]>>(bits%8)==0,"compact checkpoint padding")
        self.initial=int.from_bytes(self.stream[:4],"little")
        check(L<=self.initial<L*256,"invalid initial state")
        self.verified=False
    def point(self,j):
        check(type(j) is int and 0<=j<self.count,"checkpoint ordinal")
        bit=j*self.width;byte,shift=divmod(bit,8)
        v=(int.from_bytes(self.index[byte:byte+(shift+self.width+7)//8],"little")>>shift)&((1<<self.width)-1)
        state=v&((1<<self.state_bits)-1)
        pos=4+((v>>self.state_bits)&((1<<self.offset_bits)-1))
        prev=v>>(self.state_bits+self.offset_bits)
        check(L<=state<L*256 and 4<=pos<=len(self.stream) and prev in (0,1),"invalid packed checkpoint")
        return state,pos,prev
    def verify(self):
        raw=binary.decode_independent(binary.OUTER.pack(0,len(self.body))+self.body,self.expected)
        ordinary=indexed.checkpoints(self.stream,self.rows,self.p,self.f,self.ctx,self.stride)
        # Compare actual extracted fields against an independent sequential replay.
        for j,(state,pos,prev) in enumerate(indexed.POINT.iter_unpack(ordinary)):
            check(self.point(j)==(state,pos,prev if self.ctx else 0),"compact checkpoint mismatch")
        self.verified=True
        return raw
    def record_at(self,i):
        check(self.verified,"compact indexed view not verified")
        if type(i) is not int or not 0<=i<self.rows:raise IndexError("note ordinal")
        page,local=divmod(i,self.stride)
        state,pos,prev=self.point(page-1) if page else (self.initial,4,0)
        for _ in range(local+1):
            pos,state,prev=indexed.step(self.stream,pos,state,prev,self.p,self.f,self.ctx)
        key=self.keys[prev]
        return int.from_bytes(key[:4],"little"),key[4:]

def decode(wire,expected):
    return View(wire,expected).verify()

def compact(wire,expected):
    old=indexed.View(wire,expected)
    raw=old.verify()
    points=pack_points(old.index,old.stream,old.ctx)
    result=HEADER.pack(old.stride,len(old.body))+old.body+points
    view=View(result,expected)
    check(view.verify()==raw and len(result)<=len(wire),"compact index inverse or size regression")
    return result,dict(checkpoint_stride=old.stride,checkpoint_count=view.count,
        checkpoint_width_bits=view.width,checkpoint_bytes=len(points),
        original_checkpoint_bytes=len(old.index),saved_bytes=len(wire)-len(result),
        indexed_payload_bytes=len(result),max_symbol_steps=old.stride)

def candidates(raw,strides=STRIDES):
    result=[]
    for wire,info in indexed.candidates(raw,strides):
        payload,meta=compact(wire,len(raw))
        result.append((payload,dict(info,**{k:v for k,v in meta.items() if k not in info},
                                    checkpoint_bytes=meta["checkpoint_bytes"],
                                    indexed_payload_bytes=meta["indexed_payload_bytes"])))
    return result
