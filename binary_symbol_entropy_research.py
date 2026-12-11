"""Research tag 40: direct binary-symbol rANS; no production emission.

Two distinct exact joint record keys. Every note invokes the entropy
coder once. No note multiplicities or singleton/count-only model.
"""
import struct
import zlib
import record_dictionary_research as base
import layered_record_dictionary_research as layered

TAG=40
MAX=base.MAX
L=1<<23
HEAD=struct.Struct("<BBIHH")
OUTER=struct.Struct("<BI")
PRECISIONS=(12,16)
check=base.check

def train(ids,p,context):
    scale=1<<p;counts=[[0,0],[0,0]];prev=0
    for bit in ids:
        counts[prev if context else 0][bit]+=1;prev=bit
    def freq(c):
        n=sum(c)
        return min(scale-1,max(1,(c[0]*scale+n//2)//n)) if n else scale//2
    f0=freq(counts[0]);return (f0,freq(counts[1]) if context else f0)

def encode_ids(ids,p,f,context):
    scale=1<<p;x=L;out=bytearray()
    for i in range(len(ids)-1,-1,-1):
        bit=ids[i];zero=f[ids[i-1] if context and i else 0]
        freq,start=(zero,0) if bit==0 else (scale-zero,zero)
        threshold=((L>>p)<<8)*freq
        while x>=threshold:
            out.append(x&255);x>>=8
        x=(x//freq)*scale+x%freq+start
    return x.to_bytes(4,"little")+bytes(reversed(out))

def decode_ids(wire,rows,p,f,context):
    check(0<rows<=MAX//9 and len(wire)>=4,"invalid entropy extent")
    scale=1<<p;mask=scale-1;x=int.from_bytes(wire[:4],"little")
    check(L<=x<L*256,"invalid initial rANS state")
    pos=4;prev=0;out=bytearray()
    for _ in range(rows):
        zero=f[prev if context else 0];slot=x&mask
        bit=int(slot>=zero);freq,start=(zero,0) if bit==0 else (scale-zero,zero)
        x=freq*(x>>p)+slot-start
        while x<L:
            check(pos<len(wire),"truncated entropy stream")
            x=(x<<8)|wire[pos];pos+=1
        out.append(bit);prev=bit
    check(x==L and pos==len(wire),"noncanonical entropy termination")
    return bytes(out)

def parse_body(data,expected):
    check(HEAD.size+8+4<=len(data)<=MAX,"entropy body extent")
    p,context,rows,f0,f1=HEAD.unpack_from(data);scale=1<<p if p in PRECISIONS else 0
    check(p in PRECISIONS and context in (0,1) and 2<=rows<=expected//9
          and 0<f0<scale and 0<f1<scale and (context or f0==f1),"invalid entropy model")
    pos=HEAD.size;keys=[]
    for _ in range(2):
        check(pos+4<=len(data),"truncated key size")
        size=base.U32.unpack_from(data,pos)[0];pos+=4
        check(4<size<=base.NOTE+4 and size<=len(data)-pos,"invalid key extent")
        keys.append(data[pos:pos+size]);pos+=size
    check(keys[0]!=keys[1],"duplicate entropy keys")
    return p,context,rows,(f0,f1),keys,data[pos:]

def decode(wire,expected):
    check(type(expected) is int and 0<expected<=MAX and OUTER.size<len(wire)<=MAX,"entropy frame extent")
    codec,n=OUTER.unpack_from(wire)
    data=layered.expand(wire[OUTER.size:],codec,n)
    p,context,rows,f,keys,stream=parse_body(data,expected)
    ids=decode_ids(stream,rows,p,f,context)
    check(ids[0]==0 and 1 in ids,"noncanonical key usage")
    check(train(ids,p,context)==f,"noncanonical entropy frequencies")
    out=bytearray()
    for i in ids:
        key=keys[i];note=key[4:]
        check(len(out)+8+len(note)<=expected,"entropy decoded budget")
        out+=key[:4]+base.U32.pack(len(note))+note
    check(len(out)==expected,"entropy decoded extent")
    return bytes(out)

def decode_independent(wire,expected):
    # Independently parse the model and walk rANS states using divmod.
    check(type(expected) is int and 0<expected<=MAX and 5<len(wire)<=MAX,"entropy frame extent")
    data=layered.expand(wire[5:],wire[0],int.from_bytes(wire[1:5],"little"))
    check(len(data)>=14,"short model")
    p,ctx=data[:2];rows=int.from_bytes(data[2:6],"little")
    f=[int.from_bytes(data[6:8],"little"),int.from_bytes(data[8:10],"little")]
    check(p in (12,16) and ctx in (0,1) and 2<=rows<=expected//9,"invalid model")
    scale=2**p;check(all(0<v<scale for v in f) and (ctx or f[0]==f[1]),"invalid frequencies")
    pos=10;keys=[]
    for _ in range(2):
        check(pos+4<=len(data),"short key size")
        n=int.from_bytes(data[pos:pos+4],"little");pos+=4
        check(4<n<=base.NOTE+4 and pos+n<=len(data),"bad key size")
        keys.append(data[pos:pos+n]);pos+=n
    check(keys[0]!=keys[1] and pos+4<=len(data),"bad dictionary or state")
    state=int.from_bytes(data[pos:pos+4],"little");pos+=4
    check(L<=state<256*L,"bad state")
    prev=0;out=bytearray();counts=[[0,0],[0,0]]
    for i in range(rows):
        model=prev if ctx else 0;threshold=f[model];q,r=divmod(state,scale)
        if r<threshold:bit=0;state=q*threshold+r
        else:bit=1;state=q*(scale-threshold)+r-threshold
        check(i!=0 or bit==0,"bad first key")
        counts[model][bit]+=1;prev=bit
        while state<L:
            check(pos<len(data),"short renormalization")
            state=256*state+data[pos];pos+=1
        key=keys[bit];size=len(key)-4
        check(len(out)+8+size<=expected,"output budget")
        out+=key[:4]+size.to_bytes(4,"little")+key[4:]
    check(state==L and pos==len(data) and len(out)==expected
          and sum(c[1] for c in counts)>0,"entropy termination or key usage")
    def quant(c):
        n=c[0]+c[1]
        return max(1,min(scale-1,(c[0]*scale+n//2)//n)) if n else scale//2
    check(f[0]==quant(counts[0]) and f[1]==(quant(counts[1]) if ctx else f[0]),"model mismatch")
    return bytes(out)

def candidates(raw):
    check(0<len(raw)<=MAX,"invalid source block")
    keys=[];lookup={};ids=bytearray()
    for section,note in base.records(raw):
        key=base.U32.pack(section)+note
        if key not in lookup:
            if len(keys)==2:return []
            lookup[key]=len(keys);keys.append(key)
        ids.append(lookup[key])
    if len(keys)!=2:return []
    table=b"".join(base.U32.pack(len(key))+key for key in keys)
    result=[]
    for p in PRECISIONS:
        for context in (0,1):
            f=train(ids,p,context);stream=encode_ids(ids,p,f,context)
            data=HEAD.pack(p,context,len(ids),*f)+table+stream
            if len(data)>MAX:continue
            for codec in (0,1,2,21):
                stored=layered.compress(data,codec)
                if codec and len(stored)>=len(data):continue
                wire=OUTER.pack(codec,len(data))+stored
                if len(wire)>MAX:continue
                check(decode(wire,len(raw))==raw and decode_independent(wire,len(raw))==raw,
                      "binary entropy inverse mismatch")
                result.append((wire,dict(mode=0,rows=len(ids),bits_per_id=1,
                    entropy_stream_bytes=len(stream),entropy_body_bytes=len(data),
                    precision=p,context=context,outer_codec=codec)))
    return result
