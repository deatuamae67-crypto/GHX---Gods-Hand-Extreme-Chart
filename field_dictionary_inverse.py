"""Independent bounded inverse for hypothetical field dictionary tag 36."""
import lzma
import zlib
MAX=8<<20
NOTE=1<<20

def need(ok):
    if not ok:raise ValueError("invalid field dictionary")

def decode(payload,expected):
    need(type(expected) is int and 0<expected<=MAX and 6<len(payload)<=MAX)
    mode,codec=payload[:2];n=int.from_bytes(payload[2:6],"little");packed=payload[6:]
    need(mode in (0,1) and 4<=n<=MAX)
    if codec==0:data=packed
    elif codec==1:
        d=zlib.decompressobj()
        try:data=d.decompress(packed,n+1)
        except zlib.error as e:raise ValueError("bad deflate") from e
        need(d.eof and not d.unused_data and not d.unconsumed_tail)
    elif codec==21:
        try:
            d=lzma.LZMADecompressor(format=lzma.FORMAT_RAW,filters=[{"id":lzma.FILTER_LZMA2,"dict_size":max(4096,1<<(n-1).bit_length())}])
            data=d.decompress(packed,max_length=n+1)
        except lzma.LZMAError as e:raise ValueError("bad LZMA2") from e
        need(d.eof and not d.unused_data)
    else:raise ValueError("unknown field codec")
    need(len(data)==n);pos=4;rows=int.from_bytes(data[:4],"little");need(0<rows<=expected//9)
    streams=[]
    for column in range(5):
        need(pos+4<=n);count=int.from_bytes(data[pos:pos+4],"little");pos+=4;need(0<count<=rows)
        entries=[]
        for _ in range(count):
            need(pos+4<=n);length=int.from_bytes(data[pos:pos+4],"little");pos+=4
            need(length<=NOTE and length<=n-pos and (column!=0 or length==4) and (column not in (1,2,3) or length>0))
            value=data[pos:pos+length];pos+=length
            if column==4:need(not value or value[:1]==b",")
            entries.append(value)
        need(len(set(entries))==count)
        w=max(1,(count-1).bit_length());size=(w*rows+7)//8;need(size<=n-pos)
        bits=data[pos:pos+size];pos+=size
        if w*rows%8:need(bits[-1]>>(w*rows%8)==0)
        def tokens(entries=entries,w=w,bits=bits):
            previous=0;seen=set()
            for i in range(rows):
                bit=i*w;start=bit//8;shift=bit%8
                ident=(int.from_bytes(bits[start:start+(shift+w+7)//8],"little")>>shift)&((1<<w)-1)
                if mode:ident^=previous
                previous=ident;need(ident<len(entries))
                if ident not in seen:need(ident==len(seen));seen.add(ident)
                yield entries[ident]
            need(len(seen)==len(entries))
        streams.append(tokens())
    need(pos==n)
    out=bytearray()
    for _ in range(rows):
        section,t,l,s,suffix=(next(it) for it in streams)
        length=4+len(t)+len(l)+len(s)+len(suffix)
        need(length<=NOTE and 8+length<=expected-len(out))
        out+=section+length.to_bytes(4,"little")+b"["+t+b","+l+b","+s+suffix+b"]"
    for it in streams:need(next(it,None) is None)
    need(len(out)==expected);return bytes(out)
