"""Codec 40: exact binary record symbol rANS, no note multiplicities."""
import struct
import zlib
import bz2
import ghx_lzma
import ghx_record_dictionary as base

TAG=40
MAX=base.MAX
L=1<<23
HEAD=struct.Struct("<BBIHH")
OUTER=struct.Struct("<BI")
PRECISIONS=(12,16)
check=base.check

def compress(data,codec):
    if codec==0:return data
    if codec==1:return zlib.compress(data,9)
    if codec==2:return bz2.compress(data,9)
    if codec==21:return ghx_lzma.candidates(data)
    raise ValueError("unknown layered codec")

def expand(data,codec,n):
    check(0<n<=MAX and 0<len(data)<=MAX,"layer extent")
    if codec==0:raw=data
    elif codec==1:
        d=zlib.decompressobj()
        try:raw=d.decompress(data,n+1)
        except zlib.error as e:raise ValueError("invalid deflate layer") from e
        check(d.eof and not d.unused_data and not d.unconsumed_tail,"deflate layer termination")
    elif codec==2:
        d=bz2.BZ2Decompressor()
        try:raw=d.decompress(data,max_length=n+1)
        except (OSError,EOFError) as e:raise ValueError("invalid bzip2 layer") from e
        check(d.eof and not d.unused_data,"bzip2 layer termination")
    elif codec==21:raw=ghx_lzma.decode(data,n)
    else:raise ValueError("unknown layered codec")
    check(len(raw)==n,"layer decoded size")
    return raw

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
    data=expand(wire[OUTER.size:],codec,n)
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

def encode(raw,upper=MAX):
    check(0<len(raw)<=MAX,"invalid source block")
    keys=[];lookup={};ids=bytearray()
    for section,note in base.records(raw):
        key=base.U32.pack(section)+note
        if key not in lookup:
            if len(keys)==2:return None
            lookup[key]=len(keys);keys.append(key)
        ids.append(lookup[key])
    if len(keys)!=2:return None
    table=b"".join(base.U32.pack(len(key))+key for key in keys)
    best=None
    for p in PRECISIONS:
        for context in (0,1):
            f=train(ids,p,context);stream=encode_ids(ids,p,f,context)
            data=HEAD.pack(p,context,len(ids),*f)+table+stream
            if len(data)>MAX:continue
            for codec in (0,1,2,21):
                stored=compress(data,codec)
                if codec and len(stored)>=len(data):continue
                wire=OUTER.pack(codec,len(data))+stored
                if len(wire)>MAX or len(wire)>=upper:continue
                if best is None or len(wire)<len(best):
                    check(decode(wire,len(raw))==raw,"binary entropy inverse mismatch")
                    best=wire
    return best
