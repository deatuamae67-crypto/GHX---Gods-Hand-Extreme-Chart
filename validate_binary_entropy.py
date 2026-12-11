"""Independent bounded codec-40 inverse; no production imports."""
import bz2
import lzma
import zlib
MAX=8<<20
NOTE=1<<20
L=1<<23
def check(ok,message):
    if not ok:raise ValueError(message)
def expand(payload,codec,size):
    check(0<size<=MAX and 0<len(payload)<=MAX,"invalid byte layer extent")
    try:
        if codec==0:raw=payload
        elif codec==1:
            obj=zlib.decompressobj();raw=obj.decompress(payload,size+1)
            check(obj.eof and not obj.unused_data and not obj.unconsumed_tail,"deflate termination")
        elif codec==2:
            obj=bz2.BZ2Decompressor();raw=obj.decompress(payload,max_length=size+1)
            check(obj.eof and not obj.unused_data,"bzip2 termination")
        elif codec==21:
            obj=lzma.LZMADecompressor(format=lzma.FORMAT_RAW,filters=[{
                "id":lzma.FILTER_LZMA2,"dict_size":max(4096,1<<(size-1).bit_length())}])
            raw=obj.decompress(payload,max_length=size+1)
            check(obj.eof and not obj.unused_data,"LZMA2 termination")
        else:raise ValueError("unknown byte codec")
    except (zlib.error,lzma.LZMAError,OSError,EOFError) as e:
        raise ValueError("invalid byte layer") from e
    check(len(raw)==size,"invalid byte layer size")
    return raw

def decode(wire,expected):
    # Independently parse the model and walk rANS states using divmod.
    check(type(expected) is int and 0<expected<=MAX and 5<len(wire)<=MAX,"entropy frame extent")
    data=expand(wire[5:],wire[0],int.from_bytes(wire[1:5],"little"))
    check(len(data)>=14,"short model")
    p,ctx=data[:2];rows=int.from_bytes(data[2:6],"little")
    f=[int.from_bytes(data[6:8],"little"),int.from_bytes(data[8:10],"little")]
    check(p in (12,16) and ctx in (0,1) and 2<=rows<=expected//9,"invalid model")
    scale=2**p;check(all(0<v<scale for v in f) and (ctx or f[0]==f[1]),"invalid frequencies")
    pos=10;keys=[]
    for _ in range(2):
        check(pos+4<=len(data),"short key size")
        n=int.from_bytes(data[pos:pos+4],"little");pos+=4
        check(4<n<=NOTE+4 and pos+n<=len(data),"bad key size")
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

