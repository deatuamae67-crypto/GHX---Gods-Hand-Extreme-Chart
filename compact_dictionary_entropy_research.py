"""Tag 47: lossless compressed dictionary metadata for indexed rANS.

Exact tag-46 frequencies, entropy stream and checkpoints are unchanged.
The dictionary is decoded once, within the original raw block budget.
No note sequence transformation or multiplicity instruction.
"""
import hashlib
import struct
import zlib
import compact_frequency_entropy_research as frequency
import indexed_multisymbol_entropy_research as indexed
import multisymbol_entropy_research as multi
import record_dictionary_research as base

TAG=47
MAX=indexed.MAX
HEADER=indexed.HEADER
STRIDES=indexed.STRIDES
check=indexed.check
DICT=struct.Struct("<BII")
U32=base.U32

def varint(n):
    check(0<=n<=MAX,"dictionary integer range")
    out=bytearray()
    while n>=128:out.append((n&127)|128);n>>=7
    out.append(n)
    return bytes(out)

def prefix_length(a,b):
    # Binary search avoids a Python-level loop over large common prefixes.
    lo,hi=0,min(len(a),len(b))
    while lo<hi:
        mid=(lo+hi+1)//2
        if a[:mid]==b[:mid]:lo=mid
        else:hi=mid-1
    return lo

def serialize(keys):
    return b"".join(U32.pack(len(key))+key for key in keys)

def front_encode(keys):
    out=bytearray();previous=b""
    for key in keys:
        n=prefix_length(previous,key);suffix=key[n:]
        out+=varint(n)+varint(len(suffix))+suffix;previous=key
    return bytes(out)

def raw_keys(data,pos,k,expected):
    keys=[];size=0;seen=set()
    for _ in range(k):
        check(pos+4<=len(data),"short dictionary length")
        n=U32.unpack_from(data,pos)[0];pos+=4
        check(4<n<=base.NOTE+4 and n<=len(data)-pos,"dictionary key extent")
        size+=4+n;check(size<=expected,"dictionary raw budget")
        key=data[pos:pos+n];pos+=n
        check(key not in seen,"duplicate dictionary key");seen.add(key);keys.append(key)
    return keys,pos

def front_decode(data,k,expected):
    pos=0;previous=b"";keys=[];size=0;seen=set()
    def get():
        nonlocal pos
        n=0
        for j in range(4):
            check(pos<len(data),"short dictionary integer")
            b=data[pos];pos+=1;n|=(b&127)<<(7*j)
            if b<128:
                check((j==0 or b!=0) and n<=MAX,"noncanonical dictionary integer")
                return n
        raise ValueError("oversized dictionary integer")
    for _ in range(k):
        prefix,suffix=get(),get()
        check(prefix<=len(previous) and suffix<=len(data)-pos
              and 4<prefix+suffix<=base.NOTE+4,"front-coded key extent")
        size+=4+prefix+suffix;check(size<=expected,"dictionary raw budget")
        key=previous[:prefix]+data[pos:pos+suffix];pos+=suffix
        check(prefix_length(previous,key)==prefix and key not in seen,"noncanonical dictionary prefix")
        seen.add(key);keys.append(key);previous=key
    check(pos==len(data),"trailing front-coded dictionary bytes")
    return keys

def inflate(data,cap):
    check(0<cap<=MAX,"dictionary inflate budget")
    obj=zlib.decompressobj()
    try:out=obj.decompress(data,cap+1)
    except zlib.error as exc:raise ValueError("invalid dictionary DEFLATE") from exc
    check(len(out)<=cap and obj.eof and not obj.unused_data and not obj.unconsumed_tail,"dictionary inflate extent")
    return out

def pack_dictionary(keys):
    raw=serialize(keys);front=front_encode(keys)
    options=[(0,raw),(1,front),(2,zlib.compress(raw,9)),(3,zlib.compress(front,9))]
    return min((DICT.pack(mode,len(raw),len(data))+data for mode,data in options),
               key=lambda w:(len(w),w))

def unpack_dictionary(wire,pos,k,expected):
    check(pos+DICT.size<=len(wire),"short dictionary header")
    mode,n,stored=DICT.unpack_from(wire,pos);pos+=DICT.size
    check(9*k<=n<=expected<=MAX and 0<stored<=len(wire)-pos,"compressed dictionary extent")
    data=wire[pos:pos+stored];pos+=stored
    if mode in (0,2):
        raw=data if mode==0 else inflate(data,n)
        check(len(raw)==n,"dictionary raw extent")
        keys,end=raw_keys(raw,0,k,n);check(end==n,"trailing raw dictionary bytes")
    elif mode in (1,3):
        # Front representation has at most eight length bytes per key.
        cap=min(MAX,n+4*k)
        keys=front_decode(data if mode==1 else inflate(data,cap),k,n)
        raw=serialize(keys);check(len(raw)==n,"front-coded dictionary raw extent")
    else:raise ValueError("unknown dictionary mode")
    return raw,pos

def model_end(body,expected):
    check(multi.HEAD.size<=len(body)<=MAX,"dictionary body extent")
    p,contexts,rows,k=multi.HEAD.unpack_from(body)
    check(p in (12,16) and contexts in (1,4) and 3<=k<=256 and k<=rows<=expected//9,"dictionary model header")
    pos=multi.HEAD.size;previous=None
    for _ in range(contexts):
        previous,pos=frequency.unpack_model(body,pos,k,p,previous)
    return k,pos

def split(wire,expected):
    check(type(expected) is int and 0<expected<=MAX and HEADER.size<len(wire)<=MAX,"indexed dictionary extent")
    stride,n=HEADER.unpack_from(wire)
    check(stride in STRIDES and 0<n<=len(wire)-HEADER.size,"indexed dictionary header")
    return stride,wire[HEADER.size:HEADER.size+n],wire[HEADER.size+n:]

def expand(wire,expected):
    stride,body,index=split(wire,expected)
    k,pos=model_end(body,expected)
    raw,end=unpack_dictionary(body,pos,k,expected)
    expanded=body[:pos]+raw+body[end:]
    check(len(expanded)+len(index)+HEADER.size<=MAX,"expanded dictionary extent")
    return HEADER.pack(stride,len(expanded))+expanded+index

class View(frequency.View):
    def __init__(self,wire,expected):
        super().__init__(expand(wire,expected),expected)

def decode(wire,expected):
    return frequency.decode(expand(wire,expected),expected)

def compact(wire,expected):
    stride,body,index=split(wire,expected)
    k,pos=model_end(body,expected);keys,end=raw_keys(body,pos,k,expected)
    packed=pack_dictionary(keys)
    data=body[:pos]+packed+body[end:]
    result=HEADER.pack(stride,len(data))+data+index
    if len(result)>MAX:return None
    check(expand(result,expected)==wire,"dictionary representation mismatch")
    return result,dict(mode=packed[0],old_dictionary_bytes=end-pos,
        dictionary_bytes=len(packed),saved_bytes=len(wire)-len(result),
        stride=stride,checkpoint_bytes=len(index))

def candidates(raw,strides=STRIDES):
    digest=hashlib.sha256(raw).digest();result=[]
    # Consider every tag-45 model, not just those selected by tag 46.
    for original,info in indexed.candidates(raw,strides):
        item=frequency.compact(original,len(raw))
        if item is None:continue
        parent,model=item
        item=compact(parent,len(raw))
        if item is None:continue
        wire,meta=item
        if len(wire)>=min(len(original),len(parent)):continue
        view=View(wire,len(raw));view.verify(digest)
        check(decode(wire,len(raw))==raw,"compressed dictionary inverse")
        result.append((wire,dict(info,frequency_model=model,dictionary=meta,indexed_payload_bytes=len(wire))))
    return result
