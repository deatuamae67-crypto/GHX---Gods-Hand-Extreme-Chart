"""Reversible GHX column transform, one token per record in every column."""
import re
import struct

LIMIT = 8 << 20
NOTE_LIMIT = 1 << 20
HEAD = struct.Struct("<6I")
REC = struct.Struct("<II")
FIXED = re.compile(rb"(-?)(0|[1-9][0-9]*)(?:\.([0-9]{1,12}))?")


def put(out, n):
    if not 0 <= n < 2**64:
        raise ValueError("varint out of range")
    while n >= 128:
        out.append((n & 127) | 128)
        n >>= 7
    out.append(n)


def signed(n):
    return 2*n if n >= 0 else -2*n-1


def unsign(n):
    return (n >> 1) ^ -(n & 1)


class Cursor:
    def __init__(self, data):
        self.data, self.pos = data, 0

    def take(self, n):
        if n < 0 or self.pos + n > len(self.data):
            raise ValueError("truncated column")
        value = self.data[self.pos:self.pos+n]
        self.pos += n
        return value

    def byte(self):
        if self.pos >= len(self.data):
            raise ValueError("truncated column")
        b = self.data[self.pos]
        self.pos += 1
        return b

    def var(self):
        first = self.byte()
        if first < 128:
            return first
        value = first & 127
        for i in range(1, 10):
            b = self.byte()
            if i == 9 and b > 1:
                raise ValueError("oversized varint")
            value |= (b & 127) << (7*i)
            if b < 128:
                if b == 0:
                    raise ValueError("noncanonical varint")
                return value
        raise ValueError("unterminated varint")

    def done(self):
        return self.pos == len(self.data)


def put_blob(out, b):
    put(out, len(b))
    out.extend(b)


def get_blob(cursor):
    n = cursor.var()
    if n > NOTE_LIMIT:
        raise ValueError("oversized field")
    return cursor.take(n)


def fixed_token(token):
    m = FIXED.fullmatch(token)
    if not m or len(token) > 32:
        return None
    sign, whole, frac = m.groups()
    frac = frac or b""
    n = int(whole + frac)
    if n > 10**18 or (sign and n == 0):
        return None
    return len(frac), -n if sign else n


def spelling(scale, n):
    if abs(n) > 10**18 or not 0 <= scale <= 12:
        raise ValueError("numeric prediction out of range")
    if not scale:
        return str(n).encode("ascii")
    digits = str(abs(n)).zfill(scale + 1)
    if scale:
        digits = digits[:-scale] + "." + digits[-scale:]
    return (("-" if n < 0 else "") + digits).encode("ascii")


class Predictor:
    def __init__(self, order):
        self.order = order
        self.last = [0]*13
        self.gap = [0]*13

    def predict(self, scale):
        return (0 if self.order == 0 else self.last[scale] +
                (self.gap[scale] if self.order == 2 else 0))

    def remember(self, scale, n):
        self.gap[scale] = n-self.last[scale]
        self.last[scale] = n

    def encode(self, out, token):
        parsed = fixed_token(token)
        if parsed is None:
            out.append(13)
            put_blob(out, token)
            return
        scale, n = parsed
        out.append(scale)
        put(out, signed(n-self.predict(scale)))
        self.remember(scale, n)

    def decode(self, cursor):
        scale = cursor.byte()
        if scale == 13:
            return get_blob(cursor)
        if scale > 12:
            raise ValueError("unknown numeric tag")
        n = self.predict(scale) + unsign(cursor.var())
        token = spelling(scale, n)
        self.remember(scale, n)
        return token


def transform(raw):
    """Split canonical note JSON into five independent streams, without rounding."""
    columns = [bytearray() for _ in range(5)]
    predictors = [Predictor(2), Predictor(1), Predictor(0)]
    previous = pos = count = 0
    while pos < len(raw):
        if pos + REC.size > len(raw):
            raise ValueError("short raw record")
        section, n = REC.unpack_from(raw, pos)
        pos += REC.size
        note = raw[pos:pos+n]
        pos += n
        if not 0 < n <= NOTE_LIMIT or len(note) != n or note[:1] != b"[" or note[-1:] != b"]":
            raise ValueError("bad raw note")
        fields = note[1:-1].split(b",", 3)
        if len(fields) < 3:
            raise ValueError("missing numeric fields")
        put(columns[0], signed(section-previous))
        previous = section
        for predictor, column, field in zip(predictors, columns[1:4], fields[:3]):
            predictor.encode(column, field)
        put_blob(columns[4], b"," + fields[3] if len(fields) == 4 else b"")
        count += 1
    return HEAD.pack(count, *(len(c) for c in columns)) + b"".join(columns)


def restore(data, expected):
    if not HEAD.size <= len(data) <= LIMIT or not 0 < expected <= LIMIT:
        raise ValueError("bad transformed size")
    count, *sizes = HEAD.unpack_from(data)
    if not 0 < count <= expected // 8 or count > min(sizes) or sum(sizes)+HEAD.size != len(data):
        raise ValueError("bad column framing")
    columns = []
    pos = HEAD.size
    for n in sizes:
        columns.append(Cursor(data[pos:pos+n]))
        pos += n
    predictors = [Predictor(2), Predictor(1), Predictor(0)]
    out = bytearray()
    section = 0
    sections, times, lanes, sustains, tails = columns
    decode_time, decode_lane, decode_sustain = (p.decode for p in predictors)
    for _ in range(count):
        section += unsign(sections.var())
        if not 0 <= section < 2**32:
            raise ValueError("section out of range")
        stamp = decode_time(times)
        lane = decode_lane(lanes)
        sustain = decode_sustain(sustains)
        tail = get_blob(tails)
        if tail and not tail.startswith(b","):
            raise ValueError("bad extra fields")
        n = 4 + len(stamp) + len(lane) + len(sustain) + len(tail)
        if not 0 < n <= NOTE_LIMIT or len(out)+REC.size+n > expected:
            raise ValueError("restored size exceeds declaration")
        out.extend(REC.pack(section, n))
        out.extend(b"".join((b"[", stamp, b",", lane, b",", sustain, tail, b"]")))
    if len(out) != expected or not all(c.done() for c in columns):
        raise ValueError("column size or token count mismatch")
    return bytes(out)
