"""Bounded adaptive segmentation; no wire format changes."""
import struct

REC=struct.Struct("<II")
MIN_CHILD=1024
HEADER_COST=52
INDEX_ALLOWANCE=64


def split(raw):
    """Find the record boundary nearest the raw-byte midpoint."""
    p=count=0
    best=None
    while p<len(raw):
        if len(raw)-p<8:raise ValueError("truncated record")
        _,n=REC.unpack_from(raw,p)
        if not n or n>len(raw)-p-8:raise ValueError("invalid record length")
        p+=8+n;count+=1
        if MIN_CHILD<=p<=len(raw)-MIN_CHILD:
            key=(abs(2*p-len(raw)),p,count)
            if best is None or key<best:best=key
    return (best[1],best[2]) if best else None


def choose(raw,count,compress,adaptive=False,depth=2):
    """Return (raw, record count, codec, payload) tuples, in original order.
    Compare actual encoded payload plus BLK1 overhead and an estimated
    index allowance. At most seven compressions per initial window.
    """
    codec,payload=compress(raw)
    whole=[(raw,count,codec,payload)]
    if not adaptive or depth<=0 or len(raw)<2*MIN_CHILD:return whole
    cut=split(raw)
    if cut is None:return whole
    p,n=cut
    if not 0<n<count:raise ValueError("invalid split count")
    parts=choose(raw[:p],n,compress,True,depth-1)+choose(raw[p:],count-n,compress,True,depth-1)
    cost=lambda blocks:sum(len(b[3])+HEADER_COST+INDEX_ALLOWANCE for b in blocks)
    return parts if cost(parts)<cost(whole) else whole


def bounds(raw,decode_json,make_bounds):
    obj=make_bounds();p=0
    while p<len(raw):
        _,n=REC.unpack_from(raw,p);p+=8
        obj.add(decode_json(raw[p:p+n]));p+=n
    return obj.values()
