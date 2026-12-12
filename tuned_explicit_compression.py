"""Opt-in bounded encoder search; existing GHE byte modes only.

Parameters affect generic compression, never the number of serialized IDs.
The original selector is always a candidate. No decoder or wire changes.
"""
import bz2
import lzma
import zlib
import ctypes as C

MAX_TUNED_BYTES = 98304


def variants(mode, raw, codecs):
    """Yield ordinary streams readable by the existing mode decoders."""
    yield codecs.encode_single(mode, raw)
    if mode in (1, 2):
        for strategy in (zlib.Z_FILTERED, zlib.Z_RLE, zlib.Z_HUFFMAN_ONLY, zlib.Z_FIXED):
            c = zlib.compressobj(9, zlib.DEFLATED, 15 if mode == 1 else -15, 8, strategy)
            yield c.compress(raw) + c.flush()
    elif mode == 3:
        for level in (1, 3):
            yield bz2.compress(raw, level)
    elif mode == 4:
        for preset, lc, lp, pb in ((0,3,0,2),(9,3,0,2),(6,0,0,0),(6,0,0,2),(6,0,1,1)):
            yield lzma.compress(raw, format=lzma.FORMAT_RAW, filters=[dict(
                id=lzma.FILTER_LZMA2, dict_size=65536, preset=preset, lc=lc, lp=lp, pb=pb)])
    elif mode == 5:
        bound, compress, _, err, _, _ = codecs.zstd()
        dst = C.create_string_buffer(bound(len(raw)))
        for level in (1, 3, 9, 15, 22):
            n = compress(dst, len(dst), raw, len(raw), level)
            if err(n): raise ValueError('Zstandard compression')
            yield dst.raw[:n]
    elif mode == 6:
        bound, compress, *_ = codecs.brotli()
        dst = C.create_string_buffer(bound(len(raw)))
        for quality, window in ((4,16),(6,16),(11,16),(9,10),(11,10)):
            n = C.c_size_t(len(dst))
            if not compress(quality,window,0,len(raw),raw,C.byref(n),dst):
                raise ValueError('Brotli compression')
            yield dst.raw[:n.value]


def select(raw, codecs):
    """Return best complete existing-mode component among bounded trials.

    Search the best single stream of each codec, then try the existing
    default settings as a second layer over each winning single stream.
    Not exhaustive over every parameter/layer combination. Verify the
    final component with the existing decoder before returning it.
    """
    if not isinstance(raw, bytes) or not 0 < len(raw) <= 8 << 20:
        raise ValueError('component extent')
    best = codecs.stored(raw)
    if len(raw) <= MAX_TUNED_BYTES:
        for inner in codecs.CODECS:
            first = min(variants(inner,raw,codecs),key=lambda body:(len(body),body))
            if len(first) >= len(raw): continue
            if len(first) < len(best[1]): best = (inner,first)
            if len(first) <= 5: continue
            for outer in codecs.CODECS:
                if inner == outer: continue
                second = len(first).to_bytes(4,'little') + codecs.encode_single(outer,first)
                if len(second) < len(first) and len(second) < len(best[1]):
                    best = (inner|(outer<<4),second)
    if codecs.unpack(best[0],best[1],len(raw)) != raw:
        raise ValueError('tuned byte inverse mismatch')
    return best


def stored(raw):
    import extended_explicit_id_research as codecs
    return select(raw,codecs)
