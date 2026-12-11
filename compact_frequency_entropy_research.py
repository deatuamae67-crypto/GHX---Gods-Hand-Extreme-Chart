"""Tag 46 research: exact compact frequency tables for indexed rANS.
Preserve tag-45 entropy stream, dictionary and checkpoints verbatim.
Only model metadata is transformed; no note-count coding.
"""
import struct
import hashlib
import indexed_multisymbol_entropy_research as indexed
import multisymbol_entropy_research as multi
import adaptive_entropy_index_research as adaptive

TAG=46
MAX=indexed.MAX
HEADER=indexed.HEADER
STRIDES=indexed.STRIDES
check=indexed.check
U16=struct.Struct("<H")

def pack_model(model,p,previous=None):
    k=len(model);scale=1<<p
    check(3<=k<=256 and all(0<v<scale for v in model) and sum(model)==scale,"invalid frequency model")
    # Mode 0: omit final frequency, determined by normalization.
    options=[b"\0"+struct.pack("<"+"H"*(k-1),*model[:-1])]
    # Mode 1: baseline one, fixed-width residuals. Final value inferred.
    residual=[v-1 for v in model[:-1]]
    width=max(residual).bit_length()
    options.append(bytes((1,width))+adaptive.pack(residual,width))
    # Mode 2: sparse deviations from mandatory frequency one.
    pairs=[(i,v-1) for i,v in enumerate(model) if v!=1]
    options.append(b"\2"+U16.pack(len(pairs))+b"".join(bytes((i,))+U16.pack(v) for i,v in pairs))
    # Mode 3: reuse an identical preceding context table.
    if previous is not None and model==previous:options.append(b"\3")
    # Mode 4: uniform normalization, including remainder tie breaking.
    if model==multi.normalize([0]*k,p):options.append(b"\4")
    # Mode 5: exact frequency vocabulary with packed indices.
    table=sorted(set(model));width=(len(table)-1).bit_length()
    lookup={v:i for i,v in enumerate(table)}
    options.append(b"\5"+U16.pack(len(table))+struct.pack("<"+"H"*len(table),*table)
                   +adaptive.pack([lookup[v] for v in model],width))
    return min(options,key=lambda w:(len(w),w))

def unpack_model(data,pos,k,p,previous=None):
    check(3<=k<=256 and p in (12,16),"frequency header")
    scale=1<<p
    def take(n):
        nonlocal pos
        check(0<=n<=len(data)-pos,"truncated frequency model")
        v=data[pos:pos+n];pos+=n;return v
    def u16():return U16.unpack(take(2))[0]
    def values(n,width):
        check(0<=width<=16,"frequency bit width")
        bits=n*width;raw=take((bits+7)//8)
        if bits%8:check(raw[-1]>>(bits%8)==0,"frequency padding")
        a=int.from_bytes(raw,"little");mask=(1<<width)-1
        return [(a>>(i*width))&mask for i in range(n)]
    mode=take(1)[0]
    if mode==0:model=[u16() for _ in range(k-1)];model.append(scale-sum(model))
    elif mode==1:
        model=[v+1 for v in values(k-1,take(1)[0])];model.append(scale-sum(model))
    elif mode==2:
        n=u16();check(n<=k,"sparse frequency count");model=[1]*k;last=-1
        for _ in range(n):
            i=take(1)[0];v=u16()
            check(last<i<k and v>0,"invalid sparse frequency entry")
            model[i]+=v;last=i
    elif mode==3:
        check(previous is not None,"missing preceding frequency table");model=list(previous)
    elif mode==4:model=list(multi.normalize([0]*k,p))
    elif mode==5:
        n=u16();check(1<=n<=k,"frequency vocabulary count")
        table=[u16() for _ in range(n)]
        check(table==sorted(set(table)) and table[0]>0,"frequency vocabulary order")
        ids=values(k,(n-1).bit_length())
        check(all(i<n for i in ids) and len(set(ids))==n,"frequency vocabulary usage")
        model=[table[i] for i in ids]
    else:raise ValueError("unknown frequency mode")
    check(all(0<v<scale for v in model) and sum(model)==scale,"frequency normalization")
    return tuple(model),pos

def compress_body(body,expected):
    p,rows,models,keys,stream=multi.parse_body(body,expected)
    k=len(keys);pos=multi.HEAD.size+2*k*len(models)
    tables=[];previous=None
    for model in models:
        tables.append(pack_model(model,p,previous));previous=model
    return body[:multi.HEAD.size]+b"".join(tables)+body[pos:],tuple(t[0] for t in tables)

def expand_body(body,expected):
    check(multi.HEAD.size<=len(body)<=MAX,"compact frequency body")
    p,contexts,rows,k=multi.HEAD.unpack_from(body)
    check(p in (12,16) and contexts in (1,4) and 3<=k<=256 and k<=rows<=expected//9,"compact frequency header")
    pos=multi.HEAD.size;models=[];previous=None
    for _ in range(contexts):
        model,pos=unpack_model(body,pos,k,p,previous);models.append(model);previous=model
    raw=body[:multi.HEAD.size]+b"".join(struct.pack("<"+"H"*k,*f) for f in models)+body[pos:]
    check(len(raw)<=MAX,"expanded frequency body extent")
    multi.parse_body(raw,expected)
    return raw

def expand(wire,expected):
    check(type(expected) is int and 0<expected<=MAX and HEADER.size<len(wire)<=MAX,"compact indexed extent")
    stride,n=HEADER.unpack_from(wire)
    check(stride in STRIDES and 0<n<=len(wire)-HEADER.size,"compact indexed header")
    raw=expand_body(wire[HEADER.size:HEADER.size+n],expected)
    result=HEADER.pack(stride,len(raw))+raw+wire[HEADER.size+n:]
    check(len(result)<=MAX,"expanded indexed extent")
    return result

class View(indexed.View):
    def __init__(self,wire,expected):
        super().__init__(expand(wire,expected),expected)

def decode(wire,expected):
    return indexed.decode(expand(wire,expected),expected)

def compact(wire,expected):
    view=indexed.View(wire,expected)
    body,modes=compress_body(view.body,expected)
    result=HEADER.pack(view.stride,len(body))+body+view.index
    if len(result)>MAX:return None
    check(expand(result,expected)==wire,"frequency representation mismatch")
    k=len(view.keys);old_bytes=2*k*len(view.models)
    new_bytes=len(body)-len(view.body)+old_bytes
    return result,dict(old_model_bytes=old_bytes,model_bytes=new_bytes,model_modes=modes,
                       saved_bytes=len(wire)-len(result),checkpoint_bytes=len(view.index),
                       stride=view.stride)

def candidates(raw,strides=STRIDES):
    result=[];digest=hashlib.sha256(raw).digest()
    for wire,info in indexed.candidates(raw,strides):
        item=compact(wire,len(raw))
        if item is None:continue
        payload,meta=item
        if len(payload)>=len(wire):continue
        view=View(payload,len(raw));view.verify(digest)
        check(decode(payload,len(raw))==raw,"compact frequency inverse")
        result.append((payload,dict(info,frequency_model=meta,indexed_payload_bytes=len(payload))))
    return result
