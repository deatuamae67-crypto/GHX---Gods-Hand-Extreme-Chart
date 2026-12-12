"""GHE2: bounded generic byte-codec selection over explicit GHE1 IDs."""
import bz2
import lzma
import zlib
import explicit_id_profile_research as e

MAGIC = b'GHE2'
STRIDES = e.STRIDES + (65536,)
FILTERS = [{'id': lzma.FILTER_LZMA2, 'dict_size': 65536}]
CODECS = (1, 2, 3, 4)  # zlib, raw DEFLATE, bzip2, raw LZMA2


def encode_single(mode, data):
    if mode == 1:
        return zlib.compress(data, 9)
    if mode == 2:
        c = zlib.compressobj(9, wbits=-15)
        return c.compress(data) + c.flush()
    if mode == 3:
        return bz2.compress(data, 9)
    if mode == 4:
        return lzma.compress(data, format=lzma.FORMAT_RAW, filters=FILTERS)
    raise ValueError('unknown byte codec')


def decode_single(mode, data, size):
    e.require(0 < size <= e.MAX and 0 < len(data) <= size, 'component budget')
    try:
        if mode in (1, 2):
            d = zlib.decompressobj(15 if mode == 1 else -15)
            out = d.decompress(data, size + 1)
            e.require(not d.unconsumed_tail, 'DEFLATE tail')
        elif mode == 3:
            d = bz2.BZ2Decompressor()
            out = d.decompress(data, max_length=size + 1)
        elif mode == 4:
            d = lzma.LZMADecompressor(format=lzma.FORMAT_RAW, filters=FILTERS)
            out = d.decompress(data, max_length=size + 1)
        else:
            raise ValueError('unknown byte codec')
    except (zlib.error, OSError, EOFError, lzma.LZMAError) as exc:
        raise ValueError('invalid byte stream') from exc
    e.require(len(out) == size and d.eof and not d.unused_data, 'component extent')
    return out


def unpack(mode, data, size):
    e.require(0 < size <= e.MAX and 0 < len(data) <= size, 'stored extent')
    if mode == 0:
        e.require(len(data) == size, 'raw extent')
        return data
    if mode in CODECS:
        return decode_single(mode, data, size)
    inner, outer = mode & 15, mode >> 4
    e.require(inner in CODECS and outer in CODECS and inner != outer and len(data) > 4, 'layer mode')
    middle = e.U32.unpack_from(data)[0]
    e.require(len(data) < middle < size, 'layer shrink bounds')
    return decode_single(inner, decode_single(outer, data[4:], middle), size)


def stored(raw):
    options = [(0, raw)]
    for inner in CODECS:
        first = encode_single(inner, raw)
        if len(first) >= len(raw):
            continue
        options.append((inner, first))
        if len(first) <= 5:
            continue
        for outer in CODECS:
            if outer == inner:
                continue
            second = e.U32.pack(len(first)) + encode_single(outer, first)
            if len(second) < len(first):
                options.append((inner | (outer << 4), second))
    return min(options, key=lambda pair: (len(pair[1]), pair[0]))


class View(e.View):
    magic = MAGIC
    strides = STRIDES
    unpack_component = staticmethod(unpack)

    def audit(self):
        report = super().audit()
        report['dictionary_mode'] = e.HEAD.unpack_from(self.wire)[2]
        modes = {}
        for p in range(self.pages):
            mode = self.data[self.offset(p)]
            modes[mode] = modes.get(mode, 0) + 1
        report['page_modes'] = modes
        return report


def decode(wire, expected):
    return e.decode_view(View(wire, expected))


def candidates(raw, strides=STRIDES):
    return e.build_candidates(raw, strides, View, stored)
