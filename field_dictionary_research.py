"""Hypothetical codec 36: five dictionaries, explicit IDs for every row.

Research only. No production dispatch, no experimental GHX publication.
"""
import struct
import zlib
import ghx_lzma
import record_dictionary_research as base
import field_dictionary_inverse as independent

TAG=36
MAX=8<<20
NOTE=1<<20
OUTER=struct.Struct("<BBI")
U32=struct.Struct("<I")

def check(ok,msg):
    if not ok:raise ValueError(msg)

def fields(raw):
    columns=[[] for _ in range(5)]
    for section,note in base.records(raw):
        check(note.startswith(b"[") and note.endswith(b"]"),"unsupported note frame")
        a=note[1:-1].split(b",",3)
        check(len(a)>=3 and all(a[:3]),"unsupported field syntax")
        # No numeric conversions; suffix and number lexemes are exact bytes.
        row=(U32.pack(section),a[0],a[1],a[2],b","+a[3] if len(a)==4 else b"")
        for col,value in zip(columns,row):col.append(value)
    check(columns[0],"empty block")
    return columns

def encode_column(values,mode):
    table={};entries=[];ids=[]
    for value in values:
        if value not in table:table[value]=len(entries);entries.append(value)
        ids.append(table[value])
    w=max(1,(len(entries)-1).bit_length())
    out=bytearray(U32.pack(len(entries)))
    for value in entries:out+=U32.pack(len(value))+value
    acc=used=previous=0
    for ident in ids:
        token=ident if mode==0 else ident^previous
        previous=ident;acc|=token<<used;used+=w
        while used>=8:out.append(acc&255);acc>>=8;used-=8
    if used:out.append(acc)
    check(len(out)<=MAX,"column extent")
    return bytes(out),w

def body(raw,mode):
    check(mode in (0,1) and 0<len(raw)<=MAX,"invalid field dictionary source")
    cols=fields(raw);out=bytearray(U32.pack(len(cols[0])));width=0
    for col in cols:
        data,w=encode_column(col,mode)
        check(len(data)<=MAX-len(out),"field dictionary body extent")
        out+=data;width+=w
    return bytes(out),len(cols[0]),width

def decode(payload,expected):
    check(type(expected) is int and 0<expected<=MAX and OUTER.size<len(payload)<=MAX,"field dictionary bounds")
    mode,codec,n=OUTER.unpack_from(payload);stored=payload[OUTER.size:]
    check(mode in (0,1) and codec in (0,1,21) and 4<=n<=MAX,"field dictionary outer header")
    if codec==0:data=stored
    elif codec==1:
        stream=zlib.decompressobj()
        try:data=stream.decompress(stored,n+1)
        except zlib.error as e:raise ValueError("invalid deflate") from e
        check(stream.eof and not stream.unused_data and not stream.unconsumed_tail,"deflate termination")
    else:data=ghx_lzma.decode(stored,n)
    check(len(data)==n,"field dictionary extent")
    pos=0
    def take(k):
        nonlocal pos
        check(0<=k<=len(data)-pos,"truncated field dictionary")
        value=data[pos:pos+k];pos+=k;return value
    def u32():return U32.unpack(take(4))[0]
    rows=u32();check(0<rows<=expected//9,"field dictionary rows")
    columns=[]
    for field in range(5):
        count=u32();check(0<count<=rows,"field dictionary count")
        table=[];seen=set()
        for _ in range(count):
            length=u32();check(length<=NOTE and (field!=0 or length==4) and (field not in (1,2,3) or length>0),"field dictionary entry")
            value=take(length);check(value not in seen,"duplicate field")
            if field==4:check(not value or value.startswith(b","),"invalid suffix")
            table.append(value);seen.add(value)
        w=max(1,(count-1).bit_length());ids=take((rows*w+7)//8)
        if rows*w%8:check(ids[-1]>>(rows*w%8)==0,"nonzero ID padding")
        columns.append((table,w,ids))
    check(pos==len(data),"trailing field dictionary bytes")
    states=[[0,0,0,0] for _ in columns] # offset, accumulator, bits, previous ID
    next_ids=[0]*5;out=bytearray()
    for _ in range(rows):
        values=[]
        for j,(table,w,ids) in enumerate(columns):
            offset,acc,used,previous=states[j]
            while used<w:
                acc|=ids[offset]<<used;offset+=1;used+=8
            token=acc&((1<<w)-1);acc>>=w;used-=w
            ident=token if mode==0 else token^previous
            check(ident<len(table) and ident<=next_ids[j],"invalid field ID")
            if ident==next_ids[j]:next_ids[j]+=1
            states[j]=[offset,acc,used,ident];values.append(table[ident])
        section,t,l,s,suffix=values
        length=4+len(t)+len(l)+len(s)+len(suffix)
        check(length<=NOTE and length+8<=expected-len(out),"field dictionary output limit")
        out+=section+U32.pack(length)+b"["+t+b","+l+b","+s+suffix+b"]"
    check(len(out)==expected and all(next_ids[j]==len(c[0]) for j,c in enumerate(columns)),"field dictionary usage or extent")
    return bytes(out)

def candidates(raw):
    result=[]
    for mode in (0,1):
        try:data,rows,width=body(raw,mode)
        except ValueError:continue
        for codec,packed in ((0,data),(1,zlib.compress(data,9)),(21,ghx_lzma.candidates(data))):
            wire=OUTER.pack(mode,codec,len(data))+packed
            if len(wire)>MAX:continue
            if decode(wire,len(raw))!=raw or independent.decode(wire,len(raw))!=raw:raise ValueError("field dictionary inverse mismatch")
            result.append((wire,dict(mode=mode,codec=codec,rows=rows,bits_per_id=width,body_bytes=len(data))))
    return result
