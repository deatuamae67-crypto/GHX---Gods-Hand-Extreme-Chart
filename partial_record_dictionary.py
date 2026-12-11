"""Hypothetical tag 38: shared dictionary IDs plus exact literal escapes.

Research only. The bank grammar is unchanged from hypothetical tag 37.
One fixed-width code per note, including misses; no repeated-note counts.
"""
import shared_record_dictionary_research as base
import partial_record_dictionary_inverse as independent

TAG=38
MAX=base.MAX
NOTE=base.NOTE
U32=base.U32
BLOCK=base.BLOCK
check=base.check

def encode_block(raw,mode,entries,lookup):
    check(0<len(raw)<=MAX and mode in (0,1) and 0<len(entries)<=4096,"invalid partial block")
    escape=len(entries);w=max(1,escape.bit_length())
    ids=bytearray();sections=bytearray();literals=bytearray()
    acc=used=rows=hits=0
    for section,note in base.local.records(raw):
        key=base.key_for(section,note,mode);ident=lookup.get(key,escape)
        if mode:sections+=U32.pack(section)
        if ident==escape:literals+=U32.pack(len(key))+key
        else:hits+=1
        acc|=ident<<used;used+=w;rows+=1
        while used>=8:ids.append(acc&255);acc>>=8;used-=8
        if 4+len(sections)+len(ids)+bool(used)+len(literals)>MAX:return None
    if not hits:return None
    if used:ids.append(acc)
    data=U32.pack(rows)+sections+ids+literals
    codec,stored=base.compress(data);wire=BLOCK.pack(codec,len(data))+stored
    if len(wire)>MAX:return None
    check(decode_block(wire,len(raw),mode,entries)==raw and independent.decode(wire,len(raw),mode,entries)==raw,
          "partial dictionary inverse mismatch")
    return wire,rows,w

def decode_block(wire,expected,mode,entries):
    check(type(expected) is int and 0<expected<=MAX and BLOCK.size<len(wire)<=MAX and mode in (0,1)
          and 0<len(entries)<=4096,"invalid partial block extent")
    codec,n=BLOCK.unpack_from(wire);data=base.expand(codec,wire[BLOCK.size:],n,MAX)
    check(len(data)>=4,"short partial block")
    rows=U32.unpack_from(data)[0];check(0<rows<=expected//9,"invalid partial row count")
    escape=len(entries);w=max(1,escape.bit_length());pos=4+4*rows*mode
    end=pos+(rows*w+7)//8;check(end<=len(data),"truncated partial IDs")
    literals=end;acc=used=0;out=bytearray();keys=set(entries)
    check(len(keys)==escape,"duplicate bank entries")
    for i in range(rows):
        while used<w:
            check(pos<end,"truncated partial code")
            acc|=data[pos]<<used;pos+=1;used+=8
        ident=acc&((1<<w)-1);acc>>=w;used-=w
        check(ident<=escape,"invalid partial ID")
        if ident==escape:
            check(len(data)-literals>=4,"truncated literal size")
            length=U32.unpack_from(data,literals)[0];literals+=4
            prefix=4 if mode==0 else 0
            check(prefix<length<=NOTE+prefix and length<=len(data)-literals,"invalid literal extent")
            key=data[literals:literals+length];literals+=length
            check(key not in keys,"noncanonical literal already in bank")
        else:key=entries[ident]
        section=key[:4] if mode==0 else data[4+4*i:8+4*i];note=key[4:] if mode==0 else key
        check(len(section)==4 and 0<len(note)<=NOTE and 8+len(note)<=expected-len(out),"partial decoded budget")
        out+=section+U32.pack(len(note))+note
    check(pos==end and not acc and literals==len(data) and len(out)==expected,"partial padding or extent")
    return bytes(out)
