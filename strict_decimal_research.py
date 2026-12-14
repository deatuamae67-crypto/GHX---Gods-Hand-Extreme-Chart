"""Lossless GHXS v7–v10 column filter for a literal GHE6 dictionary.

The grid predicts only decimal spellings in keys. Every lifted key carries
a position, precision, signed error, lane and suffix reference. This filter
never reads, creates or elides an occurrence ID.
"""
import re
from struct import Struct

from compact_explicit_dictionary_research import read_var, require, varint

_PAIR = Struct('<II')
_PREFIX = re.compile(rb'\[([ \t\r\n]*)(0|[1-9][0-9]{0,9})(?:\.([0-9]{1,14}))?'
                     rb'([ \t\r\n]*),([ \t\r\n]*)(0|[1-9][0-9]{0,8})([ \t\r\n]*),')
_QUARTER = 15000
_MAX_NOTE = 1 << 20


def _zig(n):
    return 2*n if n >= 0 else -2*n-1


def _unzig(n):
    return (n >> 1) ^ -(n & 1)


def _parse(note):
    match = _PREFIX.match(note)
    if not match or int(match[2]) >= 1 << 31:
        return None
    fraction = match[3] or b''
    gaps = (match[1], match[4], match[5], match[7])
    spacing = b','.join(gaps) + b',' if any(gaps) else b''
    return int(match[2]), int(fraction or b'0'), len(fraction), int(match[6]), match.end(), spacing


def _rate(entries):
    """Choose a grid from at most 64 fractions. Its rate is explicit on wire."""
    samples = [(parts[0], parts[1], 10**parts[2]) for _, _, parts in entries if parts and parts[1]]
    if not samples:
        return _QUARTER
    if len(samples) > 64:
        samples = [samples[i*(len(samples)-1)//63] for i in range(64)]
    best = choice = 0
    for rate in range(1, 1025):
        hits = 0
        for ip, fraction, scale in samples:
            delta = (ip*rate+7500) % _QUARTER - 7500
            if abs(delta*scale + fraction*rate)*2 <= 9*rate:
                hits += 1
        if hits > best:
            best, choice = hits, rate
            if hits == len(samples):
                break
    return choice if 2*best >= len(samples) else _QUARTER


def _predict(position, rate, scale):
    whole, numerator = divmod(position*_QUARTER, rate)
    return whole, (numerator*scale + rate//2)//rate


# In v9, low lanes share a single varint with the suffix index. A large
# lane uses a disjoint escape followed by its own canonical varint.
_LANE_ESCAPE = 8 * 4096


# Numeric suffixes use one nibble per source character. No conversion to
# float is involved, including for signed zero and explicit exponents.
_DIGITS = b'0123456789.-+eE'
_TO_NIBBLE = bytes(_DIGITS.index(c) if c in _DIGITS else 255 for c in range(256))
_NIBBLE_PAIRS = tuple(bytes((_DIGITS[b & 15], _DIGITS[b >> 4]))
                      if (b & 15) < 15 and b < 240 else None for b in range(256))


def _suffix(tail):
    if tail.endswith(b']'):
        digits = tail[:-1].translate(_TO_NIBBLE)
        if 255 not in digits:
            out = bytearray(varint(2*len(tail)-1))
            for i in range(0, len(digits)-1, 2):
                out.append(digits[i] | (digits[i+1] << 4))
            if len(digits) & 1:
                out.append(digits[-1])
            return out
    return varint(2*len(tail))+tail


def _read_suffix(data, pos, number, dense):
    if dense and number & 1:
        length = (number+1)//2
        n = length//2
        require(length <= _MAX_NOTE and n <= len(data)-pos, 'packed decimal suffix extent')
        tail = bytearray()
        for b in data[pos:pos+n]:
            pair = _NIBBLE_PAIRS[b]
            require(pair is not None, 'invalid decimal nibble')
            tail += pair
        if not length & 1:
            require(tail.pop() == 48, 'decimal nibble padding')
        tail.append(93)
        return bytes(tail), pos+n
    n = number//2 if dense else number
    require(n <= min(_MAX_NOTE, len(data)-pos), 'decimal suffix extent')
    return data[pos:pos+n], pos+n


def forward(data, keys, rate=None, state=None, *, paired=False, dense=False):
    """Encode physical key components in first-use order using only integers."""
    require(1 <= keys <= 4096 and 9*keys <= len(data) <= 8 << 20, 'decimal dictionary extent')
    require(not dense or paired, 'compact properties require paired columns')
    pos = 0
    entries = []
    for _ in range(keys):
        require(pos + 8 <= len(data), 'decimal key header')
        length, section = _PAIR.unpack_from(data, pos)
        require(4 < length <= _MAX_NOTE+4 and length+4 <= len(data)-pos, 'decimal key extent')
        note = data[pos+8:pos+4+length]
        entries.append((section, note, _parse(note)))
        pos += length+4
    require(pos == len(data), 'decimal dictionary length')
    if rate is None:
        rate = _rate(entries)
    require(1 <= rate <= _QUARTER, 'decimal rate')
    fields = [bytearray() for _ in range(6)]
    suffixes = {}
    pairs = {}
    tails = bytearray()
    last = state.first if state is not None else 0
    next_symbol = 0
    for i, (section, note, parts) in enumerate(entries):
        code = precision = error = lane = 0
        suffix = note
        if parts:
            ip, fraction, p, original_lane, end, spacing = parts
            q = (ip*rate + 7500)//_QUARTER
            unit = 10**p
            a, b = _predict(q, rate, unit)
            residual = (ip-a)*unit + fraction-b
            if abs(residual) < 1 << 30:
                code = 1 + _zig(q-last)
                last = q
                precision = p | (16 if spacing else 0)
                error, lane = _zig(residual), original_lane
                suffix = spacing + note[end:]
        if not code:
            last = 0
        if state is not None and i == 0:
            state.first = last
        # A fallback is always a separate literal, even if its bytes match
        # some other key. Only the suffix of a lifted prefix can be shared.
        symbol = suffixes.get(suffix) if code else None
        if symbol is None:
            symbol = next_symbol
            next_symbol += 1
            if code:
                suffixes[suffix] = symbol
            tails += _suffix(suffix) if dense else varint(len(suffix)) + suffix
        fields[0] += varint(section)
        fields[1] += varint(code)
        if paired:
            if lane < 8:
                fields[2] += varint(8*symbol+lane)
            else:
                fields[2] += varint(_LANE_ESCAPE+symbol) + varint(lane)
            pair = (precision, error)
            if pair not in pairs:
                pairs[pair] = len(pairs)
                if dense and precision < 15 and error < 16:
                    fields[4].append(precision | (error << 4))
                else:
                    if dense:
                        fields[4].append(15)
                    fields[4] += varint(precision) + varint(error)
            fields[3] += varint(pairs[pair])
        else:
            fields[2] += varint(precision)
            fields[3] += varint(error)
            fields[4] += varint(lane)
            fields[5] += varint(symbol)
    if dense:
        first = entries[0][0]
        if first < 0xffffffff and all(item[0] == first for item in entries):
            fields[0] = varint(first+1)
        else:
            fields[0][:0] = b'\0'
    return varint(rate) + b''.join(fields) + tails


def inverse(data, keys, size, state=None, *, paired=False, dense=False):
    require(not dense or paired, 'compact properties require paired columns')
    require(1 <= keys <= 4096 and 9*keys <= size <= 8 << 20, 'decimal dictionary extent')
    pos = 0

    def read():
        nonlocal pos
        value, pos = read_var(data, pos)
        return value

    rate = read()
    require(1 <= rate <= _QUARTER, 'decimal rate')
    if paired:
        common = read() if dense else 0
        sections = [common-1]*keys if common else [read() for _ in range(keys)]
        codes = [read() for _ in range(keys)]
        lanes, symbols = [], []
        for _ in range(keys):
            token = read()
            if token < _LANE_ESCAPE:
                symbol, lane = divmod(token, 8)
            else:
                symbol, lane = token - _LANE_ESCAPE, read()
                require(8 <= lane <= 999999999, 'paired lane escape')
            require(symbol < keys, 'paired suffix bound')
            lanes.append(lane)
            symbols.append(symbol)
        # At most K pairs. Read their table only after proving dense
        # first-use order. The canonical re-encode rejects duplicate pairs.
        count = 0
        indices = []
        for _ in range(keys):
            index = read()
            require(index <= count, 'paired first-use order')
            if index == count:
                count += 1
            indices.append(index)
        pairs = []
        for _ in range(count):
            if dense:
                require(pos < len(data), 'short precision pair')
                pair = data[pos]
                pos += 1
                if pair != 15:
                    require(pair & 15 != 15, 'invalid precision pair')
                    pairs.append((pair & 15, pair >> 4))
                    continue
            pairs.append((read(), read()))
        fields = (sections, codes, [pairs[i][0] for i in indices], [pairs[i][1] for i in indices],
                  lanes, symbols)
    else:
        fields = [[read() for _ in range(keys)] for _ in range(6)]
    tails = []
    result = bytearray()
    last = state.first if state is not None else 0
    for section, code, p, error, lane, symbol in zip(*fields, strict=True):
        require(symbol <= len(tails), 'decimal suffix order')
        if symbol == len(tails):
            number = read()
            tail, pos = _read_suffix(data, pos, number, dense)
            tails.append(tail)
        prefix = b''
        tail = tails[symbol]
        if not code:
            require(not (p or error or lane), 'decimal literal fields')
            last = 0
        else:
            gaps = (b'',)*4
            if p & 16:
                p -= 16
                parts = tail.split(b',', 4)
                require(len(parts) == 5, 'decimal spacing extent')
                gaps, tail = parts[:4], parts[4]
            last += _unzig(code-1)
            residual = _unzig(error)
            require(0 <= last < 1 << 31 and p <= 14 and abs(residual) < 1 << 30
                    and lane <= 999999999, 'decimal component range')
            unit = 10**p
            whole, fraction = _predict(last, rate, unit)
            carry, fraction = divmod(fraction + residual, unit)
            whole += carry
            require(0 <= whole < 1 << 31, 'decimal timestamp range')
            prefix = b'[' + gaps[0] + b'%d' % whole
            if p:
                prefix += b'.' + str(fraction).zfill(p).encode('ascii')
            prefix += gaps[1]+b','+gaps[2]+b'%d' % lane+gaps[3]+b','
        length = len(prefix)+len(tail)
        require(0 < length <= _MAX_NOTE and length+8 <= size-len(result), 'decimal output extent')
        result += _PAIR.pack(length+4, section) + prefix + tail
    require(pos == len(data) and len(result) == size, 'decimal dictionary termination')
    restored = bytes(result)
    require(forward(restored, keys, rate, state, paired=paired, dense=dense) == data, 'noncanonical decimal dictionary')
    return restored
