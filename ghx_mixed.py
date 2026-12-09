"""GHX v0.4: independent column codecs, contextual byte streams, field dictionary."""
from collections import Counter
import struct
import ghx_columns as col
import ghx_rans

MAX = 8 << 20
CONTEXTS = 17
ENTRY = struct.Struct("<BIII")
SUBCODECS = (0, 1, 2, 3, 7, 9, 12, 13)


def context_encode(data):
    """Condition byte probabilities on the previous byte's high nibble."""
    if not 0 < len(data) <= MAX:
        raise ValueError("invalid contextual input")
    streams = [bytearray() for _ in range(CONTEXTS)]
    context = 16
    for byte in data:
        streams[context].append(byte)
        context = byte >> 4
    header = bytearray()
    body = bytearray()
    for stream in streams:
        raw = bytes(stream)
        packed = ghx_rans.encode(raw) if raw else b""
        codec, payload = (1, packed) if len(packed) < len(raw) else (0, raw)
        header.extend(struct.pack("<BII", codec, len(raw), len(payload)))
        body.extend(payload)
    return bytes(header + body)


def context_decode(data, expected):
    if not 0 < expected <= MAX or len(data) < 9*CONTEXTS:
        raise ValueError("invalid contextual framing")
    lengths = [struct.unpack_from("<BII", data, 9*i) for i in range(CONTEXTS)]
    if (sum(x[1] for x in lengths) != expected or
            9*CONTEXTS + sum(x[2] for x in lengths) != len(data) or lengths[16][1] != 1):
        raise ValueError("invalid context sizes")
    streams = []
    pos = 9*CONTEXTS
    for codec, raw_size, packed_size in lengths:
        if codec not in (0, 1) or packed_size > raw_size or (codec == 0 and packed_size != raw_size):
            raise ValueError("invalid context codec or length")
        payload = data[pos:pos+packed_size]
        pos += packed_size
        streams.append(iter(payload if codec == 0 else ghx_rans.decode(payload, raw_size)))
    out = bytearray()
    context = 16
    for _ in range(expected):
        byte = next(streams[context], None)
        if byte is None:
            raise ValueError("context exhausted")
        out.append(byte)
        context = byte >> 4
    if any(next(stream, None) is not None for stream in streams):
        raise ValueError("unused context bytes")
    return bytes(out)


def dictionary_encode(data, count):
    """A dictionary of exact suffix fields, not complete notes or repetitions."""
    cursor = col.Cursor(data)
    tails = [bytes(col.get_blob(cursor)) for _ in range(count)]
    if not cursor.done():
        raise ValueError("trailing suffix tokens")
    frequencies = Counter(tails)
    # Select repeated nonempty fields by approximate literal-byte savings.
    ranked = sorted((t for t, n in frequencies.items() if t and n > 1 and len(t) <= 65536),
                    key=lambda t: (-(len(t)*(frequencies[t]-1)), t))
    entries = []
    budget = 65536
    for tail in ranked:
        if len(entries) == 256:
            break
        if len(tail) <= budget:
            entries.append(tail)
            budget -= len(tail)
    if not entries:
        return None
    ids = {tail: i+1 for i, tail in enumerate(entries)}
    result = bytearray()
    col.put(result, len(entries))
    for tail in entries:
        col.put_blob(result, tail)
    for tail in tails:
        index = ids.get(tail, 0)
        col.put(result, index)
        if index == 0:
            col.put_blob(result, tail)
    return bytes(result)


def dictionary_decode(data, count, expected):
    if not 0 < expected <= MAX or not 0 < count <= expected:
        raise ValueError("invalid dictionary bounds")
    cursor = col.Cursor(data)
    n = cursor.var()
    if not 1 <= n <= 256:
        raise ValueError("invalid dictionary size")
    entries = []
    total = 0
    for _ in range(n):
        entry = col.get_blob(cursor)
        total += len(entry)
        if not entry.startswith(b",") or total > 65536 or entry in entries:
            raise ValueError("invalid dictionary entry")
        entries.append(entry)
    result = bytearray()
    for _ in range(count):
        index = cursor.var()
        if index > n:
            raise ValueError("invalid dictionary index")
        tail = entries[index-1] if index else col.get_blob(cursor)
        if tail and not tail.startswith(b","):
            raise ValueError("invalid suffix")
        token = bytearray()
        col.put_blob(token, tail)
        if len(result)+len(token) > expected:
            raise ValueError("dictionary output exceeds bound")
        result.extend(token)
    if not cursor.done() or len(result) != expected:
        raise ValueError("dictionary count or size mismatch")
    return bytes(result)


def encode(filtered, choose):
    """choose(data) returns (subcodec, payload), smallest tested byte encoding."""
    count, *sizes = col.HEAD.unpack_from(filtered)
    if not 0 < count <= min(sizes) or sum(sizes)+24 != len(filtered):
        raise ValueError("invalid input columns")
    header = bytearray(struct.pack("<I", count))
    body = bytearray()
    pos = 24
    for i, size in enumerate(sizes):
        raw = filtered[pos:pos+size]
        pos += size
        codec, packed = choose(raw)
        flags = codec
        intermediate = size
        if i == 4:
            dictionary = dictionary_encode(raw, count)
            if dictionary is not None and 0 < len(dictionary) <= MAX:
                alternate, payload = choose(dictionary)
                if len(payload) < len(packed):
                    flags, packed, intermediate = alternate | 128, payload, len(dictionary)
        header.extend(ENTRY.pack(flags, size, intermediate, len(packed)))
        body.extend(packed)
    return bytes(header+body)


def decode(data, expected, unpack):
    if len(data) < 4+5*ENTRY.size or not 0 < expected <= MAX:
        raise ValueError("invalid mixed-column header")
    count = struct.unpack_from("<I", data)[0]
    entries = [ENTRY.unpack_from(data, 4+i*ENTRY.size) for i in range(5)]
    if (not 0 < count <= expected//8 or 24+sum(e[1] for e in entries) > MAX
            or 4+5*ENTRY.size+sum(e[3] for e in entries) != len(data)):
        raise ValueError("invalid mixed-column sizes")
    columns = []
    pos = 4+5*ENTRY.size
    for i, (flags, raw, intermediate, packed) in enumerate(entries):
        codec = flags & 127
        dictionary = bool(flags & 128)
        if (codec not in SUBCODECS or not count <= raw <= MAX or not 0 < intermediate <= MAX
                or not 0 < packed <= intermediate or (dictionary and i != 4)
                or (not dictionary and raw != intermediate)):
            raise ValueError("invalid column entry")
        payload = unpack(codec, data[pos:pos+packed], intermediate)
        pos += packed
        columns.append(dictionary_decode(payload, count, raw) if dictionary else payload)
    filtered = col.HEAD.pack(count, *(len(c) for c in columns)) + b"".join(columns)
    return col.restore(filtered, expected)


def compact(data):
    """Replace the fixed 69-byte mixed directory with canonical varints."""
    count = struct.unpack_from("<I", data)[0]
    entries = [ENTRY.unpack_from(data, 4+i*ENTRY.size) for i in range(5)]
    out = bytearray()
    col.put(out, count)
    for flags, raw, intermediate, stored in entries:
        out.append(flags)
        col.put(out, raw)
        if flags & 128:
            col.put(out, intermediate)
        col.put(out, stored)
    return bytes(out)+data[69:]


def decode_compact(data, expected, unpack):
    if not 0 < expected <= MAX:
        raise ValueError("invalid compact size")
    cursor = col.Cursor(data)
    count = cursor.var()
    if not 0 < count <= expected//8:
        raise ValueError("invalid compact count")
    entries = []
    for i in range(5):
        flags = cursor.take(1)[0]
        raw = cursor.var()
        intermediate = cursor.var() if flags & 128 else raw
        stored = cursor.var()
        if (flags & 127 not in SUBCODECS or (flags & 128 and i != 4)
                or not count <= raw <= MAX or not 0 < stored <= intermediate <= MAX):
            raise ValueError("invalid compact entry")
        entries.append((flags, raw, intermediate, stored))
    if (24+sum(e[1] for e in entries) > MAX
            or cursor.pos+sum(e[3] for e in entries) != len(data)):
        raise ValueError("invalid compact payload lengths")
    expanded = struct.pack("<I", count)+b"".join(ENTRY.pack(*e) for e in entries)
    return decode(expanded+data[cursor.pos:], expected, unpack)
