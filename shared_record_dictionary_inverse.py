"""Independent bounded reader for research bank and tag-37 payloads."""
import hashlib
import lzma
import zlib
LIMIT=8<<20
BANK_LIMIT=1<<20
NOTE=1<<20

def need(ok):
    if not ok:raise ValueError("invalid shared record dictionary")

def integer(data):return int.from_bytes(data,"little")

def expand(kind,payload,n,limit):
    need(0<n<=limit and 0<len(payload)<=limit)
    if kind==0:raw=payload
    elif kind==1:
        try:
            d=zlib.decompressobj();raw=d.decompress(payload,n+1)
        except zlib.error as e:raise ValueError("bad deflate") from e
        need(d.eof and not d.unused_data and not d.unconsumed_tail)
    elif kind==21:
        try:
            d=lzma.LZMADecompressor(format=lzma.FORMAT_RAW,
                filters=[{"id":lzma.FILTER_LZMA2,"dict_size":max(4096,1<<(n-1).bit_length())}])
            raw=d.decompress(payload,max_length=n+1)
        except lzma.LZMAError as e:raise ValueError("bad LZMA2") from e
        need(d.eof and not d.unused_data)
    else:raise ValueError("invalid shared byte codec")
    need(len(raw)==n);return raw

def bank(wire):
    need(46<len(wire)<=46+BANK_LIMIT and wire[:4]==b"GXD1" and wire[4] in (0,1))
    mode=wire[4];n=integer(wire[6:10]);need(integer(wire[10:14])==len(wire)-46)
    raw=expand(wire[5],wire[46:],n,BANK_LIMIT);need(n>=4 and hashlib.sha256(raw).digest()==wire[14:46])
    count=integer(raw[:4]);need(0<count<=4096);entries=[];pos=4
    for _ in range(count):
        need(pos+4<=n);length=integer(raw[pos:pos+4]);pos+=4
        prefix=4 if mode==0 else 0
        need(prefix<length<=NOTE+prefix and length<=n-pos)
        entries.append(raw[pos:pos+length]);pos+=length
    need(pos==n and len(set(entries))==count)
    return mode,tuple(entries)

def block(wire,expected,mode,entries):
    need(type(expected) is int and 0<expected<=LIMIT and 5<len(wire)<=LIMIT and mode in (0,1) and 0<len(entries)<=4096)
    raw=expand(wire[0],wire[5:],integer(wire[1:5]),LIMIT);need(len(raw)>=4)
    rows=integer(raw[:4]);need(0<rows<=expected//9)
    offset=4+4*rows*mode;w=max(1,(len(entries)-1).bit_length())
    need(offset<=len(raw) and len(raw)-offset==(rows*w+7)//8)
    codes=raw[offset:]
    if rows*w%8:need(codes[-1]>>(rows*w%8)==0)
    out=bytearray()
    for i in range(rows):
        bit=i*w;start=bit//8;shift=bit%8
        ident=(integer(codes[start:start+(shift+w+7)//8])>>shift)&((1<<w)-1)
        need(ident<len(entries));key=entries[ident]
        section=key[:4] if not mode else raw[4+4*i:8+4*i]
        note=key[4:] if not mode else key
        need(len(section)==4 and 0<len(note)<=NOTE and 8+len(note)<=expected-len(out))
        out+=section+len(note).to_bytes(4,"little")+note
    need(len(out)==expected);return bytes(out)
