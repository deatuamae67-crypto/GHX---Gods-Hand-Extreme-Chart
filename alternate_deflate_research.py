"""Optional libdeflate encoder experiment; no new GHX wire mode."""
import ctypes as C
from functools import lru_cache
import tuned_explicit_compression as tuned

LEVELS=(1,3,6,9,10,11,12)
MAX_BYTES=98304


@lru_cache(maxsize=1)
def library():
    from extended_explicit_id_research import library as load
    return load('deflate','libdeflate.so.0','libdeflate.dll','deflate.dll','libdeflate.dylib')


def bind(lib,name,result,*args):
    fn=getattr(lib,name);fn.restype=result;fn.argtypes=args
    return fn


def variants(raw,lib):
    """Return strictly shrinking ordinary zlib/raw DEFLATE streams."""
    if type(raw) is not bytes or not 0<len(raw)<=MAX_BYTES:raise ValueError('component extent')
    P=C.c_void_p;S=C.c_size_t
    alloc=bind(lib,'libdeflate_alloc_compressor',P,C.c_int)
    free=bind(lib,'libdeflate_free_compressor',None,P)
    functions=tuple((mode,bind(lib,'libdeflate_'+name+'_compress',S,P,P,S,P,S)) for mode,name in ((1,'zlib'),(2,'deflate')))
    out=C.create_string_buffer(max(1,len(raw)-1))
    for level in LEVELS:
        state=alloc(level)
        if not state:raise RuntimeError('libdeflate compressor allocation')
        try:
            for mode,fn in functions:
                n=fn(state,raw,len(raw),out,len(raw)-1)
                if n:
                    if not n<len(raw):raise ValueError('libdeflate output extent')
                    yield mode,level,out.raw[:n]
        finally:free(state)


def select(raw,codecs,lib):
    """Compare existing tuned search with new single and two-layer candidates.

    Search seven levels of libdeflate, retain the best stream per mode,
    and try the six existing default outer compressors on those streams.
    Also try libdeflate as an outer layer over existing default streams.
    Only strict framed improvements may replace the baseline.
    """
    if type(raw) is not bytes or not 0<len(raw)<=MAX_BYTES:raise ValueError('component extent')
    best=tuned.select(raw,codecs);baseline=best
    singles={};trials=0;valid=0
    def offer(mode,body):
        nonlocal best,trials
        trials+=1
        if len(body)<len(best[1]):best=(mode,body)
    for mode,level,body in variants(raw,lib):
        if codecs.unpack(mode,body,len(raw))!=raw:raise ValueError('libdeflate inverse')
        valid+=1;offer(mode,body)
        if mode not in singles or len(body)<len(singles[mode]):singles[mode]=body
    for inner,first in singles.items():
        for outer in codecs.CODECS:
            if outer==inner:continue
            body=len(first).to_bytes(4,'little')+codecs.encode_single(outer,first)
            if len(body)<len(first):offer(inner|(outer<<4),body)
    for inner in codecs.CODECS:
        first=codecs.encode_single(inner,raw)
        if not 5<len(first)<len(raw):continue
        for outer,level,body in variants(first,lib):
            if inner==outer:continue
            if codecs.unpack(outer,body,len(first))!=first:raise ValueError('outer inverse')
            valid+=1
            framed=len(first).to_bytes(4,'little')+body
            if len(framed)<len(first):offer(inner|(outer<<4),framed)
    if codecs.unpack(best[0],best[1],len(raw))!=raw:raise ValueError('selected inverse')
    return best,dict(baseline_bytes=len(baseline[1]),baseline_mode=baseline[0],selected_bytes=len(best[1]),selected_mode=best[0],verified_libdeflate_streams=valid,framed_candidates=trials)
