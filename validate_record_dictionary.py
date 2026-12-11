"""Independent bounded inverse for codec 35. No production imports."""
import lzma
import struct
import zlib
LIMIT=8388608
NOTE=1048576

def need(ok):
    if not ok:raise ValueError("invalid experimental record dictionary")

def decode(payload,expected):
    need(type(expected) is int and 0<expected<=LIMIT and 6<len(payload)<=LIMIT)
    mode,codec=payload[0],payload[1];size=int.from_bytes(payload[2:6],"little");wire=payload[6:]
    need(mode in (0,1) and 8<=size<=LIMIT)
    if codec==0:raw=wire
    elif codec==1:
        stream=zlib.decompressobj()
        try:raw=stream.decompress(wire,size+1)
        except zlib.error as e:raise ValueError("bad dictionary deflate") from e
        need(stream.eof and not stream.unused_data and not stream.unconsumed_tail)
    elif codec==21:
        try:
            stream=lzma.LZMADecompressor(format=lzma.FORMAT_RAW,
                  filters=[{"id":lzma.FILTER_LZMA2,"dict_size":max(4096,1<<(size-1).bit_length())}])
            raw=stream.decompress(wire,max_length=size+1)
        except lzma.LZMAError as e:raise ValueError("bad LZMA2") from e
        need(stream.eof and not stream.unused_data)
    else:raise ValueError("unknown dictionary byte codec")
    need(len(raw)==size)
    rows,entries=struct.unpack_from("<II",raw);need(0<entries<=rows<=expected//9)
    pos=8;table=[]
    for _ in range(entries):
        need(pos+4<=size);n=int.from_bytes(raw[pos:pos+4],"little");pos+=4
        lower=4 if mode==0 else 0
        need(lower<n<=NOTE+lower and n<=size-pos)
        table.append(raw[pos:pos+n]);pos+=n
    need(len(set(table))==entries)
    section_start=pos
    if mode==1:pos+=4*rows
    bits=max(1,(entries-1).bit_length())
    need(pos<=size and size-pos==(rows*bits+7)//8)
    codes=raw[pos:]
    if rows*bits%8:need(codes[-1]>>(rows*bits%8)==0)
    out=bytearray();known=set()
    # Independent random bit extraction, not the encoder's streaming accumulator.
    for i in range(rows):
        offset=i*bits;byte=offset//8;shift=offset%8
        ident=(int.from_bytes(codes[byte:byte+(shift+bits+7)//8],"little")>>shift)&((1<<bits)-1)
        need(ident<entries)
        if ident not in known:need(ident==len(known));known.add(ident)
        entry=table[ident]
        if mode==0:section=entry[:4];note=entry[4:]
        else:section=raw[section_start+4*i:section_start+4*i+4];note=entry
        need(len(out)+8+len(note)<=expected)
        out+=section+len(note).to_bytes(4,"little")+note
    need(len(known)==entries and len(out)==expected)
    return bytes(out)
