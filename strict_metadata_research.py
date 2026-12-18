"""GHXS v8 metadata tokens and bounded outer byte codecs.

Only JSON key spellings are tokenized. No tokens identify notes, sections,
values or groups. The full projection and control byte remain SHA-256 bound.
"""
import ctypes
import lzma
import re

import extended_explicit_id_research as codecs
from compact_explicit_dictionary_research import varint, require

MAX_OUTER = 1 << 20
OUTER_MODES = (0, 2, 4, 6)
_KEYS = (
    'song', 'notes', 'sectionNotes', 'mustHitSection', 'bpm', 'keyCount',
    'lengthInSteps', 'sectionBeats', 'typeOfSection', 'changeBPM', 'altAnim',
    'gfSection', 'player1', 'player2', 'gfVersion', 'speed', 'stage',
    'validScore', 'needsVoices', 'events', 'arrowSkin', 'splashSkin', 'offset',
    'mania', 'length', 'artist', 'difficulty', 'format',
)
# These control bytes cannot occur literally in valid JSON. Preserve legal
# spaces and tabs, CR and LF. Escaped Unicode is already printable ASCII.
_CODES = [i for i in range(1, 32) if i not in (9, 10, 13)]
_TOKENS = {bytes((i,)): b'"' + name.encode('ascii') + b'":'
           for i, name in zip(_CODES, _KEYS, strict=True)}
_NAMES = {text: symbol for symbol, text in _TOKENS.items()}
_PATTERN = re.compile(rb'(?<!\\)(?:' + b'|'.join(map(re.escape, _NAMES)) + b')')


def encode(chart):
    # re.sub retains every intervening slice until the final join. A
    # manifest with millions of small sections must stay byte-bounded.
    result = bytearray()
    data = memoryview(chart)
    start = 0
    for match in _PATTERN.finditer(chart):
        result.extend(data[start:match.start()])
        result.extend(_NAMES[match[0]])
        start = match.end()
    if not start:
        return bytes(chart)
    result.extend(data[start:])
    return bytes(result)


def decode(data, limit):
    require(0 < len(data) <= limit, 'metadata extent')
    size = len(data)
    for symbol, text in _TOKENS.items():
        size += data.count(symbol)*(len(text)-1)
        require(size <= limit, 'expanded metadata extent')
    # Use one pass so expansion does not build a list of matches or slices.
    chart = bytearray()
    for c in data:
        if c < 32 and c not in (9, 10, 13):
            require(c != 0, 'unknown metadata token')
            chart += _TOKENS[bytes((c,))]
        else:
            chart.append(c)
    require(len(chart) == size and encode(chart) == data, 'noncanonical metadata')
    return bytes(chart)


def alternatives(data, *, extreme=False, fast=False, allow_brotli=True):
    """Offer bounded, ordinary compressed bytes including their length code."""
    require(0 < len(data) <= MAX_OUTER, 'outer byte budget')
    head = varint(len(data))
    for mode in ((2,) if fast else (2, 4)):
        wire = codecs.encode_single(mode, data)
        if len(wire) <= len(data):
            yield mode, head+wire
    # The LZMA2 stream includes its own literal and position settings.
    # Limit the extra passes to small projections and inner frames.
    if len(data) <= 128 << 10:
        for lc in ((0,) if fast else (0, 2, 1)):
            filters = [dict(id=lzma.FILTER_LZMA2, dict_size=65536, lc=lc, lp=0, pb=0)]
            wire = lzma.compress(data, format=lzma.FORMAT_RAW, filters=filters)
            if len(wire) <= len(data):
                yield 4, head+wire
        # Small paired columns can favor a different byte phase. LZMA2
        # carries these settings in-band and keeps the same 64 KiB window.
        high = 9 | lzma.PRESET_EXTREME
        extra = [(0, 0, 0, high)] if extreme else []
        if not allow_brotli and not fast:
            extra += [(1, 1, 1, 6), (0, 2, 0, high), (0, 0, 1, high), (2, 0, 0, high)]
        for lc, lp, pb, preset in extra:
            filters = [dict(id=lzma.FILTER_LZMA2, dict_size=65536, lc=lc, lp=lp, pb=pb,
                            preset=preset)]
            wire = lzma.compress(data, format=lzma.FORMAT_RAW, filters=filters)
            if len(wire) <= len(data):
                yield 4, head+wire
    if not allow_brotli:
        return
    try:
        bound, compress, *_ = codecs.brotli()
    except RuntimeError:
        return
    dst = ctypes.create_string_buffer(bound(len(data)))
    options = [(6, 0, 20), (6, 2, 20), (9, 0, 20)]
    if len(data) <= 128 << 10:
        options += [(11, 0, 20), (11, 2, 20), (4, 0, 16), (9, 0, 16)]
    if len(data) <= 8192:
        options += [(10, 0, 20), (11, 2, 16)]
    if fast:
        options = [(6, 0, 20)]
    for quality, mode, window in options:
        n = ctypes.c_size_t(len(dst))
        require(compress(quality, window, mode, len(data), data, ctypes.byref(n), dst), 'outer Brotli encoding')
        if n.value <= len(data):
            yield 6, head+dst.raw[:n.value]


def read_outer(stream, mode, size, limit, minimum):
    require(mode in (2, 4, 6) and minimum <= size <= min(MAX_OUTER, limit), 'outer size or byte budget')
    data = stream.read(size+1)
    require(0 < len(data) <= size, 'outer compressed byte extent')
    return codecs.decode_single(mode, data, size)
