"""Independent group parser and reconstruction using existing audit inverses."""
import struct
import validate_ghx as v
from precision_inverse import Input,decode as order0
from context_precision_inverse import decode as contextual

MAX=8<<20
RESEARCH=2<<20

def integer(n):
    if not 0<=n<2**64:raise ValueError("bad integer")
    result=bytearray()
    while n>=128:result.append(n%128+128);n//=128
    result.append(n);return bytes(result)

def decode(payload,expected):
    if not 0<len(payload)<=MAX or not 0<expected<=MAX:raise ValueError("bad extent")
    src=Input(payload);mode=src.read(1)[0];rows=src.integer();lengths=[src.integer() for _ in range(5)]
    if mode not in (0,1,2) or not 0<rows<=expected//8 or any(x<rows for x in lengths) or sum(lengths)>RESEARCH:
        raise ValueError("bad transform")
    groups=src.read(1)[0]
    if not 1<=groups<=5:raise ValueError("bad group count")
    missing=set(range(5));descriptors=[]
    for _ in range(groups):
        mask,codec=src.read(2);stored=src.integer()
        ids=[i for i in range(5) if (mask//2**i)%2]
        if not 1<=mask<=31 or not ids or not missing or min(missing)!=ids[0] or not set(ids)<=missing or codec not in (0,1,7,21,31,32):
            raise ValueError("bad partition")
        total=sum(lengths[i] for i in ids)
        if not 0<stored<=total:raise ValueError("bad payload extent")
        missing.difference_update(ids);descriptors.append((ids,codec,stored,total))
    if missing:raise ValueError("incomplete partition")
    columns=[b""]*5
    for ids,codec,stored,total in descriptors:
        packed=src.read(stored)
        if codec==31:raw=order0(packed,total)
        elif codec==32:raw=contextual(packed,total)
        elif codec==21:raw=v.inverse_raw_lzma(packed,total)
        else:raw=v.decode(codec,packed,total)
        if len(raw)!=total:raise ValueError("bad decoded group")
        cursor=0
        for i in ids:
            columns[i]=raw[cursor:cursor+lengths[i]];cursor+=lengths[i]
    if not src.done():raise ValueError("trailing payload")
    if mode==0:return v.inverse_columns(struct.pack("<6I",rows,*lengths)+b"".join(columns),expected)
    header=integer(rows)+b"".join(b"\0"+integer(n)+integer(n) for n in lengths)
    return v.inverse_predictor(header+b"".join(columns),expected)
