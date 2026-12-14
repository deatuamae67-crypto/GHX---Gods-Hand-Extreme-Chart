"""GHXS v10 removes redundant envelope fields while retaining every ID byte.

These functions operate on the v8/v9 metadata and the filtered, hash-free
frames. The original transforms and the independent per-ID verifier still
run on every frame after we restore its exact header.
"""
import re

from compact_explicit_dictionary_research import STRIDES, read_var, require, varint
from strict_columns_research import MAX_BLOCK, MAX_FILTERED
from strict_metadata_research import _CODES


# Only the chart envelope (which contains empty sectionNotes arrays) is
# eligible. First match wins. No code ever inserts a note, ID or event.
_SYNTAX = (
    b'{\x01{', b'{\x04true', b'{\x04false', b',\x04true', b',\x04false',
    b',\x03[]', b'{\x03[]', b',\x02[', b'{\x02[', b']}}', b'\x01"',
    b',\x17[]', b',\x17[', b'},', b'[]', b'":[', b'":',
) + tuple(bytes((prefix, code)) for code in _CODES for prefix in (44, 123))
_LEXEMES = {text: 128+i for i, text in enumerate(_SYNTAX)}
_PATTERN = re.compile(b'|'.join(map(re.escape, _SYNTAX)) + rb'|[\x00\x80-\xff]')


def encode(data):
    """Apply a fixed lexical code, escaping non-ASCII UTF-8 bytes."""
    output = bytearray()
    start = 0
    view = memoryview(data)
    for match in _PATTERN.finditer(data):
        output += view[start:match.start()]
        if len(match[0]) == 1:
            require(match[0][0] >= 128, 'NUL in tokenized metadata')
            output.extend((0, match[0][0]))
        else:
            output.append(_LEXEMES[match[0]])
        start = match.end()
    output += view[start:]
    return bytes(output)


def decode(data, limit):
    """Require the canonical tokenization and bound expansion before append."""
    require(0 < len(data) <= 2*limit, 'compact metadata extent')
    output = bytearray()
    i = 0
    while i < len(data):
        c = data[i]
        i += 1
        if c >= 128:
            require(c-128 < len(_SYNTAX), 'unknown metadata syntax')
            token = _SYNTAX[c-128]
            require(len(token) <= limit-len(output), 'expanded metadata syntax')
            output += token
        else:
            if not c:
                require(i < len(data) and data[i] >= 128, 'metadata UTF-8 escape')
                c = data[i]
                i += 1
            require(len(output) < limit, 'expanded metadata syntax')
            output.append(c)
    require(encode(output) == data, 'noncanonical metadata syntax')
    return bytes(output)


def _literal_size(rows, keys, step):
    require(1 <= keys <= min(rows, 4096) and step < len(STRIDES), 'compact key count or stride')
    stride = STRIDES[step]
    pages = (rows+stride-1)//stride
    return pages+(rows*max(1, (keys-1).bit_length())+7)//8


def _check(rows, raw, keys, dr, dn, sn):
    require(0 < rows <= raw//9 and raw <= MAX_BLOCK and 9*keys <= dr <= raw
            and 0 < dn <= dr and 2 <= sn <= MAX_BLOCK, 'compact GHE6 extent')


def shrink(frame, *, dense=False):
    """Replace only the GHE6 prefix. Dictionary, page table and IDs follow unchanged."""
    require(frame and frame[0] in (54, 55, 56), 'unknown compact frame')
    if frame[0] != 56:
        return frame
    rows, pos = read_var(frame, 1)
    raw, pos = read_var(frame, pos)
    require(pos+6 <= len(frame) and frame[pos:pos+4] == b'GHE6', 'compact GHE6 header')
    mode, step = frame[pos+4:pos+6]
    pos += 6
    fields = []
    for _ in range(5):
        value, pos = read_var(frame, pos)
        fields.append(value)
    keys, count, dr, dn, sn = fields
    _check(rows, raw, keys, dr, dn, sn)
    require(count == rows and (mode or dr == dn) and len(frame)-pos > sn, 'compact GHE6 geometry')
    unique = keys == rows and dr == raw
    packed = sn == _literal_size(rows, keys, step)
    flags = step | (8 if unique else 0) | (16 if packed else 0) | (32 if mode else 0)
    if dense and not mode:
        flags |= 64
    # 54 and 55 (GHE4/5) cannot collide since their low bits are 6 and 7.
    prefix = bytes((flags,))+varint(rows)+varint(raw)
    if not unique:
        prefix += varint(keys)+varint(dr)
    if mode:
        prefix += bytes((mode,))+varint(dn)
    if not packed:
        prefix += varint(sn)
    return prefix+frame[pos:]


def expand(frame, *, paired=False):
    """Parse bounded canonical fields without allocating from untrusted sizes."""
    require(frame and len(frame) <= MAX_FILTERED-32, 'compact GHE6 projection')
    flags = frame[0]
    if flags in (54, 55):
        return frame
    step = flags & 7
    require(flags < 128 and step < len(STRIDES)
            and (not flags & 64 or (paired and not flags & 32)), 'compact GHE6 flags')
    rows, pos = read_var(frame, 1)
    raw, pos = read_var(frame, pos)
    keys, dr = rows, raw
    if not flags & 8:
        keys, pos = read_var(frame, pos)
        dr, pos = read_var(frame, pos)
        require(keys != rows or dr != raw, 'redundant compact dictionary fields')
    mode, dn = 0, dr
    if flags & 32:
        require(pos < len(frame) and frame[pos], 'compact dictionary mode')
        mode = frame[pos]
        dn, pos = read_var(frame, pos+1)
    sn = literal = _literal_size(rows, keys, step)
    if not flags & 16:
        sn, pos = read_var(frame, pos)
        require(sn != literal, 'redundant compact page size')
    _check(rows, raw, keys, dr, dn, sn)
    prefix = (b'\x38'+varint(rows)+varint(raw)+b'GHE6'+bytes((mode, step))+
              b''.join(map(varint, (keys, rows, dr, dn, sn))))
    require(sn < len(frame)-pos <= MAX_FILTERED-32-len(prefix), 'compact GHE6 payload')
    return prefix+frame[pos:]
