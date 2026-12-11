"""Research tag 44: adaptive random-access checkpoint columns.

Only auxiliary rANS metadata is transformed; all note symbols are unchanged.
No production dispatch or note multiplicities.
"""
import struct
import indexed_binary_entropy_research as indexed
import compact_entropy_index_research as compact
import binary_symbol_entropy_research as binary
import record_dictionary_research as base

TAG=44
MAX=base.MAX
L=binary.L
STRIDES=indexed.STRIDES
HEADER=indexed.HEADER
check=base.check

def pack(values,width):
    check(0<=width<=32,"invalid column width")
    out=bytearray();acc=used=0
    for v in values:
        check(0<=v<1<<width,"column value extent")
        acc|=v<<used;used+=width
        while used>=8:
            out.append(acc&255);acc>>=8;used-=8
    if used:out.append(acc)
    return bytes(out)

def encode_column(values,limit):
    check(bool(values) and all(0<=v<=limit for v in values),"invalid checkpoint column")
    # Mode 0: absolute. Mode 1: minimum + residual. Mode 2: affine
    # prediction + nonnegative residual. Mode 3: metadata dictionary.
    def candidate(mode,meta,residual):
        width=max(residual).bit_length()
        return bytes((mode,width))+meta+pack(residual,width)
    options=[candidate(0,b"",values)]
    lo=min(values);options.append(candidate(1,struct.pack("<I",lo),[v-lo for v in values]))
    if len(values)>1:
        slope=(values[-1]-values[0])//(len(values)-1)
        residual=[v-i*slope for i,v in enumerate(values)]
        intercept=min(residual)
        residual=[v-intercept for v in residual]
        if max(residual)<1<<32:
            options.append(candidate(2,struct.pack("<qi",intercept,slope),residual))
    table=sorted(set(values))
    if len(table)<=256:
        lookup={v:i for i,v in enumerate(table)}
        options.append(candidate(3,struct.pack("<H",len(table))+b"".join(struct.pack("<I",v) for v in table),
                                 [lookup[v] for v in values]))
    return min(options,key=lambda w:(len(w),w))

class Column:
    def __init__(self,data,pos,count,limit):
        check(count>0 and pos+2<=len(data),"truncated checkpoint column")
        self.mode,self.width=data[pos:pos+2];pos+=2
        check(self.mode in (0,1,2,3) and self.width<=32,"invalid checkpoint column mode")
        self.count=count;self.limit=limit;self.intercept=0;self.slope=0;self.table=()
        if self.mode==1:
            check(pos+4<=len(data),"truncated column minimum")
            self.intercept=struct.unpack_from("<I",data,pos)[0];pos+=4
            check(self.intercept<=limit,"column minimum extent")
        elif self.mode==2:
            check(pos+12<=len(data),"truncated affine model")
            self.intercept,self.slope=struct.unpack_from("<qi",data,pos);pos+=12
        elif self.mode==3:
            check(pos+2<=len(data),"truncated checkpoint vocabulary")
            k=struct.unpack_from("<H",data,pos)[0];pos+=2
            check(1<=k<=min(count,256) and pos+4*k<=len(data),"invalid checkpoint vocabulary extent")
            self.table=struct.unpack_from("<"+"I"*k,data,pos);pos+=4*k
            check(tuple(sorted(set(self.table)))==self.table and self.table[-1]<=limit
                  and self.width==(k-1).bit_length(),"invalid checkpoint vocabulary")
        bits=count*self.width;end=pos+(bits+7)//8
        check(end<=len(data),"truncated packed checkpoint column")
        self.data=data[pos:end];self.end=end
        if bits%8:check(self.data[-1]>>(bits%8)==0,"checkpoint column padding")
    def at(self,i):
        check(type(i) is int and 0<=i<self.count,"checkpoint column ordinal")
        bit=i*self.width;byte,shift=divmod(bit,8)
        v=(int.from_bytes(self.data[byte:byte+(shift+self.width+7)//8],"little")>>shift)&((1<<self.width)-1)
        if self.mode==3:
            check(v<len(self.table),"checkpoint vocabulary ID");v=self.table[v]
        else:v+=self.intercept+i*self.slope
        check(0<=v<=self.limit,"checkpoint column decoded extent")
        return v

class View(compact.View):
    def __init__(self,wire,expected):
        check(type(expected) is int and 0<expected<=MAX and HEADER.size<len(wire)<=MAX,"adaptive index extent")
        wire=bytes(wire);self.expected=expected
        self.stride,n=HEADER.unpack_from(wire)
        check(self.stride in STRIDES and 0<n<=len(wire)-HEADER.size,"adaptive index header")
        self.body=wire[HEADER.size:HEADER.size+n]
        self.p,self.ctx,self.rows,self.f,self.keys,self.stream=binary.parse_body(self.body,expected)
        check(len(self.stream)>=4,"short entropy state")
        self.initial=int.from_bytes(self.stream[:4],"little")
        check(L<=self.initial<L*256,"invalid entropy state")
        self.count=(self.rows-1)//self.stride
        self.index=wire[HEADER.size+n:];pos=0;self.columns=[]
        if self.count:
            for limit in ((L*256-1,len(self.stream)-4,1) if self.ctx else (L*256-1,len(self.stream)-4)):
                column=Column(self.index,pos,self.count,limit);pos=column.end;self.columns.append(column)
        check(pos==len(self.index),"trailing adaptive checkpoint data")
        self.verified=False
    def point(self,j):
        check(type(j) is int and 0<=j<self.count,"checkpoint ordinal")
        state=self.columns[0].at(j);pos=4+self.columns[1].at(j)
        prev=self.columns[2].at(j) if self.ctx else 0
        check(L<=state<L*256,"adaptive checkpoint state")
        return state,pos,prev

def decode(wire,expected):
    return View(wire,expected).verify()

def adapt(wire,expected):
    old=compact.View(wire,expected);raw=old.verify()
    points=[old.point(j) for j in range(old.count)]
    index=b""
    if points:
        states,offsets,contexts=zip(*points)
        index=encode_column(states,L*256-1)+encode_column([v-4 for v in offsets],len(old.stream)-4)
        if old.ctx:index+=encode_column(contexts,1)
    result=HEADER.pack(old.stride,len(old.body))+old.body+index
    if len(result)>MAX:return None
    view=View(result,expected)
    check(view.verify()==raw,"adaptive checkpoint inverse mismatch")
    return result,dict(stride=old.stride,checkpoint_count=old.count,old_index_bytes=len(old.index),
        adaptive_index_bytes=len(index),saved_bytes=len(wire)-len(result),
        modes=[c.mode for c in view.columns],widths=[c.width for c in view.columns],
        max_symbol_steps=old.stride)

def candidates(raw,strides=STRIDES):
    result=[]
    for wire,info in compact.candidates(raw,strides):
        adapted=adapt(wire,len(raw))
        if adapted is None:continue
        payload,meta=adapted
        if len(payload)<len(wire):
            result.append((payload,dict(info,adaptive_index=meta)))
    return result
