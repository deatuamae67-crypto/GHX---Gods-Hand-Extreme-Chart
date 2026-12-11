"""Research tag 39: bounded ordered compression layers over explicit IDs.

Not a production codec. No generated notes, no multiplicity instructions.
Every source row has a packed ID, at least one bit before byte compression.
"""
import bz2
import struct
import zlib
import lzma
import record_dictionary_research as base
import record_dictionary_inverse as independent
import ghx_lzma

TAG=39
MAX=base.MAX
# Mode, inner codec, outer codec, dictionary body length, intermediate length.
HEADER=struct.Struct("<BBBII")
CODECS=(1,2,21)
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

def body_bytes(wire):
    check(HEADER.size<len(wire)<=MAX,"layered payload extent")
    mode,inner,outer,n,mid=HEADER.unpack_from(wire)
    check(mode in (0,1) and inner in (0,*CODECS) and outer in CODECS
          and 8<=n<=MAX-6 and 0<mid<=MAX,"layered header")
    check((inner==0 and mid==n) or (inner!=0 and mid<n),"noncanonical first layer")
    stored=wire[HEADER.size:]
    check(len(stored)<mid,"noncanonical final layer")
    return mode,expand(expand(stored,outer,mid),inner,n)

def decode(wire,expected):
    check(type(expected) is int and 0<expected<=MAX,"invalid expected extent")
    mode,data=body_bytes(wire)
    return base.unpack_body(data,mode,expected)

def decode_independent(wire,expected):
    # Parse the framing independently and use the independently implemented
    # random-bit dictionary inverse. Standard library codecs are shared.
    independent.need(type(expected) is int and 0<expected<=MAX and 11<len(wire)<=MAX)
    mode,inner,outer=wire[:3]
    n=int.from_bytes(wire[3:7],"little");mid=int.from_bytes(wire[7:11],"little")
    independent.need(mode in (0,1) and inner in (0,1,2,21) and outer in (1,2,21)
                     and 8<=n<=MAX-6 and 0<mid<=MAX and len(wire)-11<mid
                     and ((inner==0 and mid==n) or (inner!=0 and mid<n)))
    def inverse(payload,c,size):
        try:
            if c==0:result=payload
            elif c==1:
                obj=zlib.decompressobj();result=obj.decompress(payload,size+1)
                independent.need(obj.eof and not obj.unused_data and not obj.unconsumed_tail)
            elif c==2:
                obj=bz2.BZ2Decompressor();result=obj.decompress(payload,size+1)
                independent.need(obj.eof and not obj.unused_data)
            else:
                obj=lzma.LZMADecompressor(format=lzma.FORMAT_RAW,filters=[{
                    "id":lzma.FILTER_LZMA2,"dict_size":max(4096,1<<(size-1).bit_length())}])
                result=obj.decompress(payload,size+1)
                independent.need(obj.eof and not obj.unused_data)
        except (OSError,EOFError,zlib.error,lzma.LZMAError) as e:
            raise ValueError("invalid independent layer") from e
        independent.need(len(result)==size)
        return result
    raw=inverse(inverse(wire[11:],outer,mid),inner,n)
    # Reuse the independent codec-35 stored-body reader. No full GHX
    # archive is constructed or accepted.
    return independent.decode(bytes((mode,0))+n.to_bytes(4,"little")+raw,expected)

def candidates(raw):
    result=[]
    for mode in base.MODES:
        try:data,rows,distinct,width=base.body(raw,mode)
        except ValueError:continue
        if len(data)>MAX-6:continue
        first={c:compress(data,c) for c in CODECS}
        for inner,mid in ((0,data),*first.items()):
            if inner and len(mid)>=len(data):continue
            for outer in CODECS:
                stored=first[outer] if inner==0 else compress(mid,outer)
                if len(stored)>=len(mid):continue
                wire=HEADER.pack(mode,inner,outer,len(data),len(mid))+stored
                if len(wire)>MAX:continue
                check(decode(wire,len(raw))==raw and decode_independent(wire,len(raw))==raw,
                      "layered dictionary inverse mismatch")
                result.append((wire,dict(mode=mode,rows=rows,distinct=distinct,
                    bits_per_id=width,inner=inner,outer=outer,
                    layers=1+bool(inner),body_bytes=len(data),intermediate_bytes=len(mid))))
    return result

def symbol_metrics(raw):
    """Measure complete-record symbols before any generic byte codec.

    Entropy is an empirical model estimate, not stored bytes or an
    alternative chart representation. The fixed-width stream always
    has at least one explicit ID bit per original record.
    """
    from collections import Counter
    from math import log2, fsum
    check(0<len(raw)<=MAX,"invalid symbol metric extent")
    counts=Counter((section,note) for section,note in base.records(raw))
    rows=sum(counts.values());distinct=len(counts)
    check(rows>0,"empty symbol metrics")
    width=base.width(distinct)
    id_bits=rows*width
    dictionary_bytes=base.BODY.size+sum(8+len(note) for section,note in counts)
    return dict(rows=rows,distinct=distinct,explicit_id_bits=id_bits,
                dictionary_bytes=dictionary_bytes,
                body_bytes=dictionary_bytes+(id_bits+7)//8,
                empirical_zero_order_bits=fsum(n*log2(rows/n) for n in counts.values()))


class DictionaryView:
    """Bounded block-local direct ID access; input must be verified first.

    Decodes generic byte layers once; does not materialize the note sequence.
    Each record lookup performs a fixed-width extraction and dictionary access.
    Returning bytes costs O(note length). This is not a global ordinal index.
    """
    def __init__(self,wire):
        mode,data=body_bytes(wire);self.mode=mode;self.data=data
        self.rows,count=base.BODY.unpack_from(data)
        check(0<count<=self.rows<=MAX//9,"invalid dictionary counters")
        pos=base.BODY.size;entries=[]
        for _ in range(count):
            check(pos+4<=len(data),"truncated dictionary")
            n=base.U32.unpack_from(data,pos)[0];pos+=4
            prefix=4 if mode==0 else 0
            check(prefix<n<=base.NOTE+prefix and n<=len(data)-pos,"invalid entry")
            entries.append(data[pos:pos+n]);pos+=n
        check(len(set(entries))==count,"duplicate dictionary entries")
        self.entries=tuple(entries);self.sections=pos
        self.start=pos+4*self.rows*mode;self.width=base.width(count)
        check(self.start+(self.rows*self.width+7)//8==len(data),"invalid ID extent")
        if self.rows*self.width%8:
            check(data[-1]>>(self.rows*self.width%8)==0,"invalid ID padding")
    def record_at(self,i):
        if type(i) is not int or not 0<=i<self.rows:raise IndexError("note ordinal")
        bit=i*self.width;pos=self.start+bit//8;shift=bit%8
        ident=(int.from_bytes(self.data[pos:pos+(shift+self.width+7)//8],"little")>>shift)&((1<<self.width)-1)
        check(ident<len(self.entries),"invalid dictionary ID")
        entry=self.entries[ident]
        if self.mode==0:return base.U32.unpack_from(entry)[0],entry[4:]
        return base.U32.unpack_from(self.data,self.sections+4*i)[0],entry
