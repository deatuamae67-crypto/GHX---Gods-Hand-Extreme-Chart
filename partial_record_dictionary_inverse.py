"""Independent random-bit-access inverse for hypothetical tag 38."""
import shared_record_dictionary_inverse as base
LIMIT=8<<20
NOTE=1<<20
need=base.need
integer=base.integer

def decode(wire,expected,mode,entries):
    need(type(expected) is int and 0<expected<=LIMIT and 5<len(wire)<=LIMIT and mode in (0,1) and 0<len(entries)<=4096)
    data=base.expand(wire[0],wire[5:],integer(wire[1:5]),LIMIT);need(len(data)>=4)
    rows=integer(data[:4]);need(0<rows<=expected//9)
    escape=len(entries);width=max(1,escape.bit_length());start=4+4*rows*mode
    end=start+(rows*width+7)//8;need(end<=len(data))
    codes=data[start:end];literal=end
    if rows*width%8:need(codes[-1]>>(rows*width%8)==0)
    keys=set(entries);need(len(keys)==escape);out=bytearray()
    for i in range(rows):
        bit=i*width;byte=bit//8;shift=bit%8
        code=(integer(codes[byte:byte+(shift+width+7)//8])>>shift)&((1<<width)-1)
        need(code<=escape)
        if code==escape:
            need(literal+4<=len(data));n=integer(data[literal:literal+4]);literal+=4
            prefix=4 if mode==0 else 0
            need(prefix<n<=NOTE+prefix and literal+n<=len(data))
            key=data[literal:literal+n];literal+=n;need(key not in keys)
        else:key=entries[code]
        section=key[:4] if mode==0 else data[4+4*i:8+4*i];note=key[4:] if mode==0 else key
        need(len(section)==4 and 0<len(note)<=NOTE and len(out)+8+len(note)<=expected)
        out+=section+len(note).to_bytes(4,"little")+note
    need(literal==len(data) and len(out)==expected);return bytes(out)
