"""Reversible GHXS v3 filter for literal GHE6 components.

All rows retain their positive-width IDs. A group of eight rows contributes
one byte to every bit plane. Up to seven final rows stay packed as-is.
The filter only rearranges transport bytes, before ordinary Zstandard.
"""
from functools import lru_cache
from struct import Struct

import strict_decimal_research as decimal

from explicit_id_profile_research import id_at, pack_ids

from compact_explicit_dictionary_research import STRIDES, read_var, varint, require

U32 = Struct('<I')
MAX_BLOCK = 8 << 20
MAX_NOTE = 1 << 20
MAX_FRAME = MAX_BLOCK + 41
MAX_FILTERED = MAX_FRAME + (64 << 10)


def _prefix(note):
    """Lift only a canonical integer after the opening bracket. Preserve the rest verbatim."""
    if not note.startswith(b'['):
        return None, note
    end = 1
    while end < len(note) and 48 <= note[end] <= 57 and end <= 11:
        end += 1
    if end == 1 or end > 11 or (end > 2 and note[1] == 48):
        return None, note
    n = int(note[1:end])
    return (n, note[end:]) if n < 1 << 31 else (None, note)


def _parts(rest):
    left, first, rest = rest.partition(b',')
    middle, second, right = rest.partition(b',')
    return left + first, middle + second, right


class PrefixState:
    """One integer from the preceding literal dictionary, local to this projection."""
    def __init__(self):
        self.first = 0


def _forward(data, keys, state=None):
    pos = 0
    previous = state.first if state is not None else 0
    sections, numbers = bytearray(), bytearray()
    fields = [[], [], []]
    for i in range(keys):
        require(pos + 8 <= len(data), 'column key header')
        n, section = U32.unpack_from(data, pos)[0], U32.unpack_from(data, pos+4)[0]
        require(4 < n <= MAX_NOTE+4 and n+4 <= len(data)-pos, 'column key extent')
        prefix, rest = _prefix(data[pos+8:pos+4+n])
        pos += 4+n
        sections += varint(section)
        code = 0
        if prefix is not None:
            diff = prefix - previous
            code = 1 + ((diff << 1) ^ (diff >> 31))
        numbers += varint(code)
        previous = prefix or 0
        if state is not None and i == 0:
            state.first = previous
        for column, value in zip(fields, _parts(rest), strict=True):
            column.append(value)
    require(pos == len(data), 'column dictionary extent')
    out = sections + numbers
    for column in fields:
        for value in column:
            out += varint(len(value))
        last = b''
        for value in column:
            overlap = min(len(last), len(value))
            out.extend((a-b) & 255 for a, b in zip(value, last))
            out += value[overlap:]
            last = value
    return bytes(out)


def _inverse(data, keys, size, state=None):
    pos = 0

    def read():
        nonlocal pos
        value, pos = read_var(data, pos)
        return value

    sections = [read() for _ in range(keys)]
    notes = []
    remaining = size - 8 * keys
    previous = state.first if state is not None else 0
    for _ in range(keys):
        code = read()
        if code:
            delta = code-1
            previous += (delta >> 1) ^ -(delta & 1)
            require(0 <= previous < 1 << 31, 'column integer range')
            prefix = b'[%d' % previous
        else:
            previous, prefix = 0, b''
        remaining -= len(prefix)
        require(remaining >= 0, 'column prefix extent')
        notes.append(bytearray(prefix))
    for _ in range(3):
        lengths = [read() for _ in range(keys)]
        n = sum(lengths)
        require(n <= min(remaining, len(data)-pos), 'column length extent')
        remaining -= n
        last = b''
        for note, length in zip(notes, lengths, strict=True):
            require(len(note)+length <= MAX_NOTE, 'column note extent')
            value = bytearray(data[pos:pos+length])
            pos += length
            for i in range(min(len(value), len(last))):
                value[i] = (value[i] + last[i]) & 255
            note.extend(value)
            last = value
    require(not remaining and pos == len(data), 'column dictionary extent')
    restored = b''.join(U32.pack(len(note)+4)+U32.pack(section)+note
                        for section, note in zip(sections, notes, strict=True))
    require(_forward(restored, keys, state) == data, 'noncanonical column dictionary')
    return restored


@lru_cache(maxsize=24)
def _plane_tables(width, inverse):
    # Every group of eight IDs occupies exactly 'width' bytes. Precompute
    # only how the bits move between byte positions, never the ID values.
    require(1 <= width <= 12, 'literal ID width')
    moves = [{} for _ in range(width)]
    for bit in range(8*width):
        dest = 8*(bit%width) + bit//width
        a,b = (dest,bit) if inverse else (bit,dest)
        moves[b//8].setdefault(a//8, []).append((1 << (a%8),1 << (b%8)))
    def table(bits):
        lookup = bytearray(256)
        for mask, value in bits:
            for start in range(mask, 256, 2*mask):
                for i in range(start, start+mask):
                    lookup[i] |= value
        return bytes(lookup)
    return tuple(tuple((source,table(bits)) for source,bits in part.items()) for part in moves)


def _planes(data, rows, width, stride, inverse):
    """Permute literal ID bits. Leave internally compressed streams alone."""
    pages = (rows+stride-1)//stride
    if len(data) != pages + (rows*width+7)//8 or width == 1:
        return data
    result = bytearray(data)
    tables = _plane_tables(width, inverse)
    pos = 0
    for first in range(0, rows, stride):
        n = min(stride, rows-first)
        require(data[pos] == 0, 'literal ID page mode')
        pos += 1
        groups = n//8
        if groups:
            end = pos+width*groups
            columns = ([data[i:i+groups] for i in range(pos,end,groups)] if inverse else
                       [data[pos+i:end:width] for i in range(width)])
            for j, sources in enumerate(tables):
                # Translate all groups at once. The masks of contributions
                # from different input bytes are disjoint, including tails.
                column = 0
                for index, lookup in sources:
                    column |= int.from_bytes(columns[index].translate(lookup), 'little')
                raw = column.to_bytes(groups, 'little')
                if inverse:
                    result[pos+j:end:width] = raw
                else:
                    result[pos+j*groups:pos+(j+1)*groups] = raw
        pos += (n*width+7)//8
    require(pos == len(data), 'literal ID extent')
    return bytes(result)


def _rank(dictionary, data, keys, rows, width, stride, inverse):
    """Permute literal keys and every ID together, preserving the original width.

    The canonical GHXO dictionary has first-use order. During the inverse
    each newly encountered rank gets exactly one original key index.
    """
    entries, values = [], []
    pos = 0
    for _ in range(keys):
        require(pos+8 <= len(dictionary), 'rank key header')
        length = U32.unpack_from(dictionary, pos)[0]
        require(4 < length <= MAX_NOTE+4 and length+4 <= len(dictionary)-pos, 'rank key extent')
        entry = dictionary[pos:pos+length+4]
        entries.append(entry)
        values.append(_prefix(entry[8:])[0] or 0)
        pos += length+4
    require(pos == len(dictionary), 'rank dictionary extent')
    mapping = [None]*keys
    order = []
    if not inverse:
        order = sorted(range(keys), key=values.__getitem__)
        if all(i == j for i, j in enumerate(order)):
            return dictionary, data
        for rank, original in enumerate(order):
            mapping[original] = rank

    def remap(page, count):
        for i in range(count):
            symbol = id_at(page, i, width)
            require(symbol < keys, 'rank ID range')
            if inverse and mapping[symbol] is None:
                mapping[symbol] = len(order)
                order.append(symbol)
            yield mapping[symbol]

    result = bytearray()
    pos = 0
    for start in range(0, rows, stride):
        count = min(stride, rows-start)
        bits = count*width
        end = pos+1+(bits+7)//8
        require(end <= len(data) and data[pos] == 0, 'rank literal page extent')
        if bits % 8:
            require(data[end-1] >> (bits % 8) == 0, 'rank page padding')
        result.append(0)
        result += pack_ids(remap(data[pos+1:end], count), width)
        pos = end
    require(pos == len(data) and len(order) == keys, 'rank coverage')
    if inverse:
        require(all((values[i-1], mapping[i-1]) < (values[i], mapping[i]) for i in range(1, keys)),
                'noncanonical dictionary ranks')
    return b''.join(entries[i] for i in order), bytes(result)


def _gray(data, rows, width, stride, inverse):
    """Reversible Gray filter within each bit plane. No bit or tail is omitted."""
    if width == 1 or len(data) != (rows+stride-1)//stride+(rows*width+7)//8:
        return data
    result = bytearray(data)
    pos = 0
    for start in range(0, rows, stride):
        n = min(stride, rows-start)
        groups = n//8
        pos += 1
        for bit in range(width):
            p = pos+bit*groups
            word = int.from_bytes(data[p:p+groups], 'little')
            if inverse:
                shift = 1
                while shift < 8*groups:
                    word ^= word >> shift
                    shift *= 2
            else:
                word ^= word >> 1
            result[p:p+groups] = word.to_bytes(groups, 'little')
        pos += (n*width+7)//8
    return bytes(result)


def transform(frame, *, inverse=False, ranked=False, state=None, decimal_columns=False, paired=False,
              dense=False):
    """Filter one compact frame. Its original SHA-256 remains attached."""
    require(not paired or decimal_columns, 'paired columns need decimal fields')
    require(not dense or paired, 'compact properties require paired columns')
    require(36 <= len(frame) <= (MAX_FILTERED if inverse else MAX_FRAME)
            and frame[0] in (54, 55, 56), 'column frame extent')
    if frame[0] != 56:
        require(len(frame) <= MAX_FRAME, 'legacy compact extent')
        return frame
    rows, pos = read_var(frame, 1)
    raw, pos = read_var(frame, pos)
    pos += 32
    require(0 < rows <= raw//9 and raw <= MAX_BLOCK and pos+6 <= len(frame)
            and frame[pos:pos+4] == b'GHE6', 'column frame header')
    mode, stride_id = frame[pos+4:pos+6]
    pos += 6
    fields = []
    for _ in range(5):
        number, pos = read_var(frame, pos)
        fields.append(number)
    keys, count, dr, dn, sn = fields
    require(1 <= keys <= min(rows, 4096) and count == rows and 9*keys <= dr <= raw
            and 0 < dn <= dr and 2 <= sn <= MAX_BLOCK and stride_id < len(STRIDES), 'column geometry')
    width, stride = max(1, (keys-1).bit_length()), STRIDES[stride_id]
    pages = (rows+stride-1)//stride
    directory = ((pages-1)*(sn-1).bit_length()+7)//8
    end = len(frame) - sn - directory
    require(pos < end and pos+dn+directory+sn <= MAX_FRAME, 'column component extent')
    dictionary = frame[pos:end]
    if not inverse or mode:
        require(len(dictionary) == dn, 'column dictionary length')
    data = frame[-sn:]
    if inverse:
        if dense and not mode:
            data = _gray(data, rows, width, stride, True)
        data = _planes(data, rows, width, stride, True)
    if not mode:
        require(dr == dn, 'literal dictionary length')
        if inverse:
            dictionary = (decimal.inverse(dictionary, keys, dr, state, paired=paired, dense=dense) if decimal_columns
                          else _inverse(dictionary, keys, dr, state))
        if ranked and sn == pages+(rows*width+7)//8:
            dictionary, data = _rank(dictionary, data, keys, rows, width, stride, inverse)
        if not inverse:
            dictionary = (decimal.forward(dictionary, keys, state=state, paired=paired, dense=dense) if decimal_columns
                          else _forward(dictionary, keys, state))
    if not inverse:
        data = _planes(data, rows, width, stride, False)
        if dense and not mode:
            data = _gray(data, rows, width, stride, False)
    result = frame[:pos]+dictionary+frame[end:-sn]+data
    require(len(result) <= (MAX_FRAME if inverse else MAX_FILTERED), 'filtered frame extent')
    return result
