"""Bounded adaptive segmentation; no wire format changes."""
import struct

REC=struct.Struct("<II")
MIN_CHILD=1024
HEADER_COST=52
INDEX_ALLOWANCE=64


def split_candidates(raw):
    """Nearest midpoint and nearest section transition, if distinct."""
    p=count=0
    best=section_best=None
    previous=None
    while p<len(raw):
        if len(raw)-p<8:raise ValueError("truncated record")
        section,n=REC.unpack_from(raw,p)
        if previous is not None and section!=previous and MIN_CHILD<=p<=len(raw)-MIN_CHILD:
            key=(abs(2*p-len(raw)),p,count)
            if section_best is None or key<section_best:section_best=key
        previous=section
        if not n or n>len(raw)-p-8:raise ValueError("invalid record length")
        p+=8+n;count+=1
        if MIN_CHILD<=p<=len(raw)-MIN_CHILD:
            key=(abs(2*p-len(raw)),p,count)
            if best is None or key<best:best=key
    return [(x[1],x[2]) for x in (best,section_best) if x is not None and
            (x is best or x!=best)]


def split(raw):
    candidates=split_candidates(raw)
    return candidates[0] if candidates else None


def choose(raw,count,compress,adaptive=False,depth=2):
    """Return (raw, record count, codec, payload) tuples, in original order.
    Compare actual encoded payload plus BLK1 overhead and an estimated
    index allowance. At most thirteen compressions per initial window.
    """
    codec,payload=compress(raw)
    whole=[(raw,count,codec,payload)]
    if not adaptive or depth<=0 or len(raw)<2*MIN_CHILD:return whole
    cuts=split_candidates(raw)
    if depth<2:cuts=cuts[:1]
    cost=lambda blocks:sum(len(b[3])+HEADER_COST+INDEX_ALLOWANCE for b in blocks)
    best=whole
    for p,n in cuts:
        if not 0<n<count:raise ValueError("invalid split count")
        parts=choose(raw[:p],n,compress,True,depth-1)+choose(raw[p:],count-n,compress,True,depth-1)
        if cost(parts)<cost(best):best=parts
    return best


def bounds(raw,decode_json,make_bounds):
    obj=make_bounds();p=0
    while p<len(raw):
        _,n=REC.unpack_from(raw,p);p+=8
        obj.add(decode_json(raw[p:p+n]));p+=n
    return obj.values()


class WindowCache:
    """One exact input window; no references or repetition opcodes in output.

    The caller must keep the compressor and adaptive policy fixed for the
    lifetime of this cache. Returned tuples and bytes are immutable.
    """
    def __init__(self,compress,adaptive=False,enabled=True):
        self.compress=compress;self.adaptive=adaptive;self.enabled=enabled
        self.raw=None;self.count=0;self.parts=()
        self.hits=0;self.misses=0

    def choose(self,raw,count):
        if self.enabled and count==self.count and raw==self.raw:
            self.hits+=1;return self.parts
        self.misses+=1
        parts=tuple(choose(raw,count,self.compress,self.adaptive))
        if self.enabled:self.raw,self.count,self.parts=raw,count,parts
        return parts
