"""Research tag 41: bounded multialphabet direct rANS over exact records.

No production emission, repeat instructions or generated notes.
Each source record contributes one symbol and each decoded symbol one record.
"""
import bisect
import struct
import record_dictionary_research as base
import layered_record_dictionary_research as layered

TAG=41
MAX=base.MAX
L=1<<23
HEAD=struct.Struct("<BBIH")
OUTER=struct.Struct("<BI")
PRECISIONS=(12,16)
MAX_KEYS=256
check=base.check

def normalize(counts,p):
    scale=1<<p;k=len(counts);total=sum(counts)
    check(3<=k<=MAX_KEYS and k<scale,"invalid alphabet")
    weights=counts if total else [1]*k
    total=sum(weights);remaining=scale-k
    parts=[divmod(v*remaining,total) for v in weights]
    f=[1+q for q,_ in parts]
    order=sorted(range(k),key=lambda i:(-parts[i][1],i))
    for i in order[:scale-sum(f)]:f[i]+=1
    return tuple(f)

def train(ids,k,p,contexts):
    counts=[[0]*k for _ in range(contexts)];prev=0
    for symbol in ids:
        counts[prev%contexts][symbol]+=1;prev=symbol
    return tuple(normalize(c,p) for c in counts)

def cumulative(f):
    out=[0]
    for v in f:out.append(out[-1]+v)
    return out

def encode_ids(ids,p,models):
    scale=1<<p;x=L;out=bytearray();contexts=len(models)
    starts=[cumulative(f) for f in models]
    for i in range(len(ids)-1,-1,-1):
        m=ids[i-1]%contexts if i else 0
        symbol=ids[i];freq=models[m][symbol];start=starts[m][symbol]
        threshold=((L>>p)<<8)*freq
        while x>=threshold:
            out.append(x&255);x>>=8
        x=(x//freq)*scale+x%freq+start
    return x.to_bytes(4,"little")+bytes(reversed(out))

def decode_ids(stream,rows,p,models):
    check(0<rows<=MAX//9 and len(stream)>=4,"invalid entropy extent")
    scale=1<<p;x=int.from_bytes(stream[:4],"little");pos=4;prev=0
    check(L<=x<L*256,"invalid initial state")
    starts=[cumulative(f) for f in models];out=bytearray()
    for _ in range(rows):
        m=prev%len(models);slot=x&(scale-1)
        symbol=bisect.bisect_right(starts[m],slot)-1
        x=models[m][symbol]*(x>>p)+slot-starts[m][symbol]
        while x<L:
            check(pos<len(stream),"truncated entropy stream")
            x=(x<<8)|stream[pos];pos+=1
        out.append(symbol);prev=symbol
    check(x==L and pos==len(stream),"invalid entropy termination")
    return bytes(out)

def parse_body(data,expected):
    check(HEAD.size<=len(data)<=MAX,"body extent")
    p,contexts,rows,k=HEAD.unpack_from(data)
    check(p in PRECISIONS and contexts in (1,4) and 3<=k<=MAX_KEYS
          and k<=rows<=expected//9,"invalid model header")
    pos=HEAD.size;models=[]
    for _ in range(contexts):
        check(pos+2*k<=len(data),"truncated frequencies")
        f=struct.unpack_from("<"+"H"*k,data,pos);pos+=2*k
        check(all(f) and sum(f)==1<<p,"invalid frequencies")
        models.append(f)
    keys=[]
    for _ in range(k):
        check(pos+4<=len(data),"truncated key size")
        n=base.U32.unpack_from(data,pos)[0];pos+=4
        check(4<n<=base.NOTE+4 and n<=len(data)-pos,"invalid key extent")
        keys.append(data[pos:pos+n]);pos+=n
    check(len(set(keys))==k and len(data)-pos>=4,"invalid dictionary or stream")
    return p,rows,tuple(models),keys,data[pos:]

def decode(wire,expected):
    check(type(expected) is int and 0<expected<=MAX and OUTER.size<len(wire)<=MAX,"frame extent")
    codec,n=OUTER.unpack_from(wire)
    p,rows,models,keys,stream=parse_body(layered.expand(wire[OUTER.size:],codec,n),expected)
    ids=decode_ids(stream,rows,p,models)
    check(list(dict.fromkeys(ids))==list(range(len(keys))),"invalid key usage")
    check(train(ids,len(keys),p,len(models))==models,"noncanonical model")
    out=bytearray()
    for symbol in ids:
        key=keys[symbol];note=key[4:]
        check(len(out)+8+len(note)<=expected,"decoded budget")
        out+=key[:4]+base.U32.pack(len(note))+note
    check(len(out)==expected,"decoded extent")
    return bytes(out)

def decode_independent(wire,expected):
    # Separate framing and dense slot-table inverse, sharing byte codecs.
    check(type(expected) is int and 0<expected<=MAX and 5<len(wire)<=MAX,"frame extent")
    data=layered.expand(wire[5:],wire[0],int.from_bytes(wire[1:5],"little"))
    check(len(data)>=8,"short header")
    p,contexts=data[:2];rows=int.from_bytes(data[2:6],"little");k=int.from_bytes(data[6:8],"little")
    check(p in (12,16) and contexts in (1,4) and 3<=k<=256 and k<=rows<=expected//9,"bad model")
    scale=2**p;pos=8;models=[];slots=[]
    for _ in range(contexts):
        check(pos+2*k<=len(data),"short frequencies")
        f=tuple(int.from_bytes(data[j:j+2],"little") for j in range(pos,pos+2*k,2));pos+=2*k
        check(min(f)>0 and sum(f)==scale,"bad frequencies")
        table=bytearray()
        for i,v in enumerate(f):table.extend(bytes([i])*v)
        slots.append(table);models.append(f)
    keys=[]
    for _ in range(k):
        check(pos+4<=len(data),"short key size")
        n=int.from_bytes(data[pos:pos+4],"little");pos+=4
        check(4<n<=base.NOTE+4 and pos+n<=len(data),"bad key size")
        keys.append(data[pos:pos+n]);pos+=n
    check(len(set(keys))==k and pos+4<=len(data),"bad dictionary")
    x=int.from_bytes(data[pos:pos+4],"little");pos+=4
    check(L<=x<L*256,"bad initial state")
    out=bytearray();ids=bytearray();seen=set();prev=0
    starts=[cumulative(f) for f in models]
    for _ in range(rows):
        m=prev%contexts;q,slot=divmod(x,scale);symbol=slots[m][slot]
        x=q*models[m][symbol]+slot-starts[m][symbol]
        while x<L:
            check(pos<len(data),"short renormalization")
            x=256*x+data[pos];pos+=1
        if symbol not in seen:
            check(symbol==len(seen),"noncanonical first use");seen.add(symbol)
        ids.append(symbol);prev=symbol;key=keys[symbol];n=len(key)-4
        check(len(out)+8+n<=expected,"output budget")
        out+=key[:4]+n.to_bytes(4,"little")+key[4:]
    check(x==L and pos==len(data) and len(out)==expected and len(seen)==k,"bad termination")
    check(train(ids,k,p,contexts)==tuple(models),"bad model normalization")
    return bytes(out)

def candidates(raw):
    check(0<len(raw)<=MAX,"source extent")
    keys=[];lookup={};ids=bytearray()
    for section,note in base.records(raw):
        key=base.U32.pack(section)+note
        if key not in lookup:
            if len(keys)==MAX_KEYS:return []
            lookup[key]=len(keys);keys.append(key)
        ids.append(lookup[key])
    k=len(keys)
    if k<3:return []
    table=b"".join(base.U32.pack(len(key))+key for key in keys)
    result=[]
    for p in PRECISIONS:
        for contexts in (1,4):
            models=train(ids,k,p,contexts);stream=encode_ids(ids,p,models)
            data=HEAD.pack(p,contexts,len(ids),k)+b"".join(struct.pack("<"+"H"*k,*f) for f in models)+table+stream
            if len(data)>MAX:continue
            for codec in (0,1,2,21):
                stored=layered.compress(data,codec)
                if codec and len(stored)>=len(data):continue
                wire=OUTER.pack(codec,len(data))+stored
                if len(wire)>MAX:continue
                check(decode(wire,len(raw))==raw and decode_independent(wire,len(raw))==raw,"entropy inverse mismatch")
                result.append((wire,dict(mode=0,rows=len(ids),bits_per_id=base.width(k),
                    distinct=k,precision=p,contexts=contexts,outer_codec=codec,
                    entropy_stream_bytes=len(stream),entropy_body_bytes=len(data))))
    return result
