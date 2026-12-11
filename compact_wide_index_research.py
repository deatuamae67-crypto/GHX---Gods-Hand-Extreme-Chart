"""Tag 50: compact random-access metadata for wide-alphabet tag 49.
Only checkpoint bytes change; all note coding transitions stay identical.
"""
import hashlib
import struct
import wide_entropy_research as w

TAG=50
MAX=w.MAX
STRIDES=w.STRIDES
require=w.require
COLUMN=struct.Struct('<BB')
AFFINE=struct.Struct('<qi')
U16=struct.Struct('<H')


def pack(values,width):
    require(0<=width<=32,'column width')
    acc=bits=0;out=bytearray()
    for value in values:
        require(0<=value<1<<width,'column value')
        acc|=value<<bits;bits+=width
        while bits>=8:out.append(acc&255);acc>>=8;bits-=8
    if bits:out.append(acc)
    return bytes(out)


def encode_column(values,limit):
    values=tuple(values)
    require(bool(values) and all(0<=v<=limit for v in values),'column bounds')
    width=max(values).bit_length()
    options=[COLUMN.pack(0,width)+pack(values,width)]
    minimum=min(values);residual=[v-minimum for v in values];width=max(residual).bit_length()
    options.append(COLUMN.pack(1,width)+w.U32.pack(minimum)+pack(residual,width))
    if len(values)>1:
        slope=(values[-1]-values[0])//(len(values)-1)
        shifted=[v-i*slope for i,v in enumerate(values)]
        origin=min(shifted);residual=[v-origin for v in shifted];width=max(residual).bit_length()
        if width<=32:
            options.append(COLUMN.pack(2,width)+AFFINE.pack(origin,slope)+pack(residual,width))
    table=sorted(set(values))
    if len(table)<=256:
        lookup={v:i for i,v in enumerate(table)};width=(len(table)-1).bit_length()
        options.append(COLUMN.pack(3,width)+U16.pack(len(table))+b''.join(w.U32.pack(v) for v in table)+pack((lookup[v] for v in values),width))
    return min(options,key=lambda b:(len(b),b))


class Column:
    def __init__(self,data,pos,count,limit):
        require(0<count<=MAX//9 and 0<=limit<1<<32,'column bounds')
        self.count=count;self.limit=limit
        def take(n):
            nonlocal pos
            require(0<=n<=len(data)-pos,'column extent')
            b=data[pos:pos+n];pos+=n;return b
        self.mode,self.width=COLUMN.unpack(take(COLUMN.size))
        require(self.mode<=3 and self.width<=32,'column header')
        self.origin=self.slope=0;self.table=()
        if self.mode==1:self.origin=w.U32.unpack(take(4))[0]
        elif self.mode==2:
            self.origin,self.slope=AFFINE.unpack(take(AFFINE.size))
            require(-(1<<48)<=self.origin<=1<<48,'affine origin')
        elif self.mode==3:
            n=U16.unpack(take(2))[0]
            require(1<=n<=min(count,256) and self.width==(n-1).bit_length(),'column dictionary header')
            self.table=tuple(w.U32.unpack(take(4))[0] for _ in range(n))
            require(tuple(sorted(set(self.table)))==self.table and self.table[-1]<=limit,'column dictionary order')
        bits=count*self.width;self.data=take((bits+7)//8)
        if bits%8:require(self.data[-1]>>(bits%8)==0,'column padding')
        self.end=pos
    def at(self,i):
        require(type(i) is int and 0<=i<self.count,'column ordinal')
        bit=i*self.width;byte,shift=divmod(bit,8)
        n=(shift+self.width+7)//8
        value=(int.from_bytes(self.data[byte:byte+n],'little')>>shift)&((1<<self.width)-1)
        if self.mode==3:
            require(value<len(self.table),'column dictionary ID');value=self.table[value]
        else:value+=self.origin+i*self.slope
        require(0<=value<=self.limit,'column value bounds')
        return value


class View(w.View):
    def _load_index(self):
        self.columns=[];pos=0
        if self.count:
            for limit in (w.L*256-1,len(self.stream)-4):
                c=Column(self.index,pos,self.count,limit);self.columns.append(c);pos=c.end
        require(pos==len(self.index),'compact checkpoint extent')
    def point(self,j):
        require(type(j) is int and 0<=j<self.count,'checkpoint ordinal')
        x=self.columns[0].at(j);pos=4+self.columns[1].at(j)
        require(w.L<=x<w.L*256,'checkpoint state')
        return x,pos


def expand(wire,expected):
    v=View(wire,expected)
    prefix=wire[:len(wire)-len(v.index)]
    index=b''.join(w.POINT.pack(*v.point(j)) for j in range(v.count))
    require(len(prefix)+len(index)<=MAX,'expanded checkpoint extent')
    return prefix+index


def compact(wire,expected):
    v=w.View(wire,expected);index=b''
    if v.count:
        states,offsets=zip(*(v.point(j) for j in range(v.count)))
        index=encode_column(states,w.L*256-1)+encode_column([p-4 for p in offsets],len(v.stream)-4)
    result=wire[:len(wire)-len(v.index)]+index
    require(expand(result,expected)==wire,'checkpoint identity')
    return result,dict(old_index_bytes=len(v.index),index_bytes=len(index),saved_bytes=len(wire)-len(result),stride=v.stride)


def decode(wire,expected):
    v=View(wire,expected)
    raw=w.decode(expand(wire,expected),expected)
    v.verify(hashlib.sha256(raw).digest())
    return raw


def candidates(raw,strides=STRIDES):
    result=[];digest=hashlib.sha256(raw).digest()
    for wire,info in w.candidates(raw,strides):
        compacted,meta=compact(wire,len(raw))
        if len(compacted)>=len(wire):continue
        View(compacted,len(raw)).verify(digest)
        require(decode(compacted,len(raw))==raw,'compact checkpoint inverse')
        result.append((compacted,dict(info,compact_index=meta,payload_bytes=len(compacted))))
    return result
