"""GHE3: additional bounded generic byte codecs over explicit ID pages.
Requires native zstd and Brotli shared libraries. No note grammar changes.
"""
import ctypes as C
import os
from pathlib import Path
from ctypes.util import find_library
from functools import lru_cache
import explicit_id_profile_research as e
import layered_explicit_id_research as g

MAGIC = b'GHE3'
STRIDES = g.STRIDES
CODECS = g.CODECS + (5, 6)  # Zstandard, Brotli
S = C.c_size_t
V = C.c_void_p
I = C.c_int


def library(name, *fallback):
    # Windows CPython uses restricted DLL search; allow an explicitly
    # configured library directory, including dependent native DLLs.
    directory = os.environ.get('GHX_CODEC_LIBRARY_DIR')
    if directory and os.name == 'nt':
        root = Path(directory).resolve(strict=True)
        with os.add_dll_directory(str(root)):
            for filename in (name + '.dll', 'lib' + name + '.dll', *fallback):
                path = root / filename
                if path.is_file():
                    try:
                        return C.CDLL(str(path))
                    except OSError:
                        pass
    for path in (find_library(name), *fallback):
        if path:
            try:
                return C.CDLL(path)
            except OSError:
                pass
    raise RuntimeError('missing shared library: ' + name)


def bind(lib, name, result, *args):
    f = getattr(lib, name)
    f.restype = result
    f.argtypes = args
    return f


@lru_cache(maxsize=1)
def zstd():
    lib = library('zstd', 'zstd.dll', 'libzstd.dll', 'libzstd.so.1', 'libzstd.dylib')
    return (bind(lib,'ZSTD_compressBound',S,S),
            bind(lib,'ZSTD_compress',S,V,S,V,S,I),
            bind(lib,'ZSTD_decompress',S,V,S,V,S),
            bind(lib,'ZSTD_isError',C.c_uint,S),
            bind(lib,'ZSTD_getFrameContentSize',C.c_ulonglong,V,S),
            bind(lib,'ZSTD_findFrameCompressedSize',S,V,S))


@lru_cache(maxsize=1)
def brotli():
    enc = library('brotlienc', 'brotlienc.dll', 'libbrotlienc.dll', 'libbrotlienc.so.1', 'libbrotlienc.dylib')
    dec = library('brotlidec', 'brotlidec.dll', 'libbrotlidec.dll', 'libbrotlidec.so.1', 'libbrotlidec.dylib')
    return (bind(enc,'BrotliEncoderMaxCompressedSize',S,S),
            bind(enc,'BrotliEncoderCompress',I,I,I,I,S,V,C.POINTER(S),V),
            bind(dec,'BrotliDecoderCreateInstance',V,V,V,V),
            bind(dec,'BrotliDecoderDestroyInstance',None,V),
            bind(dec,'BrotliDecoderDecompressStream',I,V,C.POINTER(S),C.POINTER(V),C.POINTER(S),C.POINTER(V),C.POINTER(S)))


def encode_single(mode, data):
    if mode in g.CODECS:
        return g.encode_single(mode,data)
    if mode == 5:
        bound,compress,_,err,_,_ = zstd()
        dst = C.create_string_buffer(bound(len(data)))
        n = compress(dst,len(dst),data,len(data),19)
        e.require(not err(n),'Zstandard compression')
        return dst.raw[:n]
    if mode == 6:
        bound,compress,*_ = brotli()
        dst = C.create_string_buffer(bound(len(data))); n = S(len(dst))
        e.require(bool(compress(9,16,0,len(data),data,C.byref(n),dst)),'Brotli compression')
        return dst.raw[:n.value]
    raise ValueError('unknown byte codec')


def decode_single(mode,data,size):
    e.require(0<size<=e.MAX and 0<len(data)<=size,'component budget')
    if mode in g.CODECS:
        return g.decode_single(mode,data,size)
    dst = C.create_string_buffer(size)
    if mode == 5:
        _,_,decompress,err,content,extent = zstd()
        e.require(data.startswith(b'\x28\xb5\x2f\xfd'),'Zstandard frame magic')
        e.require(content(data,len(data))==size and extent(data,len(data))==len(data),'Zstandard frame extent')
        n = decompress(dst,size,data,len(data))
        e.require(not err(n) and n==size,'Zstandard output extent')
    elif mode == 6:
        _,_,create,destroy,decompress = brotli()
        state = create(None,None,None)
        e.require(bool(state),'Brotli decoder allocation')
        src = C.create_string_buffer(data); available = S(len(data)); space = S(size)
        inp = V(C.addressof(src)); out = V(C.addressof(dst)); total = S(0)
        try:
            result = decompress(state,C.byref(available),C.byref(inp),C.byref(space),C.byref(out),C.byref(total))
            e.require(result==1 and available.value==0 and space.value==0 and total.value==size,'Brotli output extent')
        finally:
            destroy(state)
    else:
        raise ValueError('unknown byte codec')
    return dst.raw


def unpack(mode,data,size):
    e.require(0<size<=e.MAX and 0<len(data)<=size,'stored extent')
    if mode == 0:
        e.require(len(data)==size,'raw extent');return data
    if mode in CODECS:
        return decode_single(mode,data,size)
    inner,outer = mode&15,mode>>4
    e.require(inner in CODECS and outer in CODECS and inner!=outer and len(data)>4,'layer mode')
    middle = e.U32.unpack_from(data)[0]
    e.require(len(data)<middle<size,'layer shrink bounds')
    return decode_single(inner,decode_single(outer,data[4:],middle),size)


def stored(raw):
    options = [(0,raw)]
    for inner in CODECS:
        first = encode_single(inner,raw)
        if len(first)>=len(raw):continue
        options.append((inner,first))
        if len(first)<=5:continue
        for outer in CODECS:
            if outer==inner:continue
            second = e.U32.pack(len(first))+encode_single(outer,first)
            if len(second)<len(first):options.append((inner|(outer<<4),second))
    return min(options,key=lambda pair:(len(pair[1]),pair[0]))


class View(g.View):
    magic = MAGIC
    unpack_component = staticmethod(unpack)


def decode(wire,expected):
    return e.decode_view(View(wire,expected))


def candidates(raw,strides=STRIDES,*,compressor=None):
    return e.build_candidates(raw,strides,View,stored if compressor is None else compressor)
