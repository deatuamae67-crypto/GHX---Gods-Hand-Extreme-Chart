"""Streaming, occurrence-preserving partitioning of verified raw GHX blocks.

This is an encoder policy, not a wire format. Input records use <II> section
and note length, followed by exact note bytes. No note is synthesized.
"""
import struct

REC = struct.Struct('<II')
MAX_BLOCK = 8 << 20
MAX_NOTE = 1 << 20
DEFAULT_TARGET = 4 << 20
MAX_KEYS = 4096


def require(ok, message):
    if not ok:
        raise ValueError(message)


def partition(blocks, *, target=DEFAULT_TARGET, key_limit=MAX_KEYS, merge=False, align_rows=0):
    """Yield (raw, rows) in original order, with bounded output extent/alphabet.

    blocks yields (raw bytes, expected count) from a digest-verified source.
    A record larger than target is emitted alone, within MAX_NOTE+8 bytes.
    The caller must exhaust the iterator and validate the final source digest
    before publishing. Previously yielded blocks are provisional on failure.
    Memory includes one input block, one output buffer, and its distinct keys.
    When merging, align_rows can force cuts at global ordinal multiples.
    Additional byte/key cuts never move the next ordinal boundary.
    """
    require(type(target) is int and REC.size+1 <= target <= MAX_BLOCK, 'block target')
    require(type(key_limit) is int and 1 <= key_limit <= MAX_KEYS, 'block key limit')
    require(type(merge) is bool, 'merge policy')
    require(type(align_rows) is int and 0 <= align_rows <= 1 << 20 and (merge or not align_rows),
            'ordinal alignment requires merging')
    consumed = window_bytes = 0
    buf = bytearray(); keys = set(); rows = 0
    for raw, expected in blocks:
        require(type(raw) is bytes and 0 < len(raw) <= MAX_BLOCK, 'source block extent')
        require(type(expected) is int and 0 < expected <= len(raw)//9, 'source block count')
        pos = found = 0
        while pos < len(raw):
            require(len(raw)-pos >= REC.size, 'short record')
            section, size = REC.unpack_from(raw, pos)
            end = pos+REC.size+size
            require(0 < size <= MAX_NOTE and end <= len(raw), 'record extent')
            require(found < expected, 'source block count')
            key = (section, raw[pos+REC.size:end])
            cut = align_rows and (consumed % align_rows == 0 or window_bytes+end-pos > target)
            if cut:
                window_bytes = 0
            if rows and (cut or len(buf)+end-pos > target or (key not in keys and len(keys) >= key_limit)):
                yield bytes(buf), rows
                buf.clear(); keys.clear(); rows = 0
            if align_rows:
                window_bytes += end-pos
                consumed += 1
            buf.extend(raw[pos:end]); keys.add(key); rows += 1
            found += 1; pos = end
        require(found == expected, 'source block count')
        if not merge and rows:
            yield bytes(buf), rows
            buf.clear(); keys.clear(); rows = 0
    if rows:
        yield bytes(buf), rows
