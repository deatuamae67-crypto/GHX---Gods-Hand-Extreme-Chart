"""GHE1 research profile: one nonempty fixed-width ID per input record.
Generic compression is confined to bounded independently decoded pages.
No production GHX registration or assertion of external eligibility.
"""
import hashlib
import struct
import zlib
from array import array

MAGIC = b'GHE1'
MAX = 8 << 20
NOTE = 1 << 20
STRIDES = (256, 1024, 4096, 16384)
HEAD = struct.Struct('<4sBBHIIIII')
REC = struct.Struct('<II')
U32 = struct.Struct('<I')


def require(ok, message):
    if not ok:
        raise ValueError(message)


def inflate(data, size):
    require(0 < size <= MAX, 'inflate budget')
    decoder = zlib.decompressobj()
    try:
        raw = decoder.decompress(data, size + 1)
    except zlib.error as exc:
        raise ValueError('bad DEFLATE') from exc
    require(len(raw) == size and decoder.eof and not decoder.unused_data
            and not decoder.unconsumed_tail, 'inflate extent')
    return raw


def stored(raw):
    compressed = zlib.compress(raw, 9)
    return (1, compressed) if len(compressed) < len(raw) else (0, raw)


def unpack(mode, data, size):
    require(mode in (0, 1), 'storage mode')
    raw = inflate(data, size) if mode else data
    require(len(raw) == size, 'storage extent')
    return raw


def pack_ids(ids, width):
    require(1 <= width <= 12, 'ID width')
    out = bytearray()
    acc = bits = 0
    for value in ids:
        require(0 <= value < 1 << width, 'ID value')
        acc |= value << bits
        bits += width
        while bits >= 8:
            out.append(acc & 255)
            acc >>= 8
            bits -= 8
    if bits:
        out.append(acc)
    return bytes(out)


def id_at(data, i, width):
    """Read the fixed-width slot directly, touching at most three bytes."""
    bit = i * width
    byte, shift = bit >> 3, bit & 7
    value = data[byte]
    if shift + width > 8:
        value |= data[byte + 1] << 8
        if shift + width > 16:
            value |= data[byte + 2] << 16
    return (value >> shift) & ((1 << width) - 1)


class View:
    magic = MAGIC
    strides = STRIDES
    unpack_component = staticmethod(unpack)

    def __init__(self, wire, expected):
        require(type(expected) is int and 0 < expected <= MAX and 4 <= len(wire) <= MAX, 'frame extent')
        self.wire = bytes(wire)
        self.expected = expected
        fields, self.header_size = self.read_header(self.wire)
        magic, width, dm, k, rows, stride, dr, dn, sn = fields
        self.dictionary_mode, self.dictionary_size = dm, dn
        require(magic == self.magic and 1 <= k <= 4096 and width == max(1, (k - 1).bit_length()), 'explicit header')
        require(stride in self.strides and k <= rows <= expected // 9 and 9 * k <= dr <= expected and 0 < dn <= dr, 'component bounds')
        self.width, self.rows, self.stride = width, rows, stride
        self.pages = (rows + stride - 1) // stride
        start = self.header_size + dn
        end = start + self.directory_size(sn)
        require(end + sn == len(wire), 'frame size')
        dictionary = self.unpack_dictionary(dm, self.wire[self.header_size:start], dr, k)
        self.keys = []
        seen = set()
        pos = 0
        for _ in range(k):
            require(pos + 4 <= dr, 'key length')
            length = U32.unpack_from(dictionary, pos)[0]
            pos += 4
            require(4 < length <= NOTE + 4 and length <= dr - pos, 'key extent')
            key = dictionary[pos:pos + length]
            pos += length
            require(key not in seen, 'duplicate key')
            seen.add(key)
            self.keys.append(key)
        require(pos == dr, 'trailing dictionary')
        self.directory = memoryview(self.wire)[start:end]
        self.data = memoryview(self.wire)[end:]
        self.validate_directory(sn)
        require(self.offset(0) == 0 and self.offset(self.pages) == sn, 'directory sentinels')
        last = 0
        for page in range(self.pages):
            nxt = self.offset(page + 1)
            n = self.page_count(page)
            require(last < nxt <= sn and 2 <= nxt - last <= 1 + (n * width + 7) // 8, 'page extent')
            last = nxt
        self.cache = None
        self.verified = False

    def read_header(self, wire):
        require(len(wire) >= HEAD.size, 'frame extent')
        return HEAD.unpack_from(wire), HEAD.size

    def unpack_dictionary(self, mode, data, size, keys):
        return self.unpack_component(mode, data, size)

    def directory_size(self, stored_size):
        return 4 * (self.pages + 1)

    def validate_directory(self, stored_size):
        pass

    def offset(self, page):
        return U32.unpack_from(self.directory, page * 4)[0]

    def page_count(self, page):
        return min(self.stride, self.rows - page * self.stride)

    def page(self, page):
        require(0 <= page < self.pages, 'page ordinal')
        if self.cache is not None and self.cache[0] == page:
            return self.cache[1]
        data = self.data[self.offset(page):self.offset(page + 1)]
        bits = self.page_count(page) * self.width
        raw = self.unpack_component(data[0], bytes(data[1:]), (bits + 7) // 8)
        if bits % 8:
            require(raw[-1] >> (bits % 8) == 0, 'page padding')
        self.cache = (page, raw)
        return raw

    def verify(self, digest=None, *, visitor=None, ordered=None):
        """Hash each ID separately. The optional running digest is provisional until success."""
        self.verified = False
        self.cache = None
        sha = hashlib.sha256()
        size = distinct = rows = 0
        # Cache the framing of short keys. This stays bounded by the
        # dictionary, even if the frame has many more slots than keys.
        fields = [None] * len(self.keys)
        for page in range(self.pages):
            data = self.page(page)
            count = self.page_count(page)
            require(len(data) == (count*self.width+7)//8, 'page extent')
            for i in range(count):
                symbol = id_at(data, i, self.width)
                require(symbol < len(fields), 'ID range')
                item = fields[symbol]
                if item is None:
                    require(symbol == distinct, 'first-use order')
                    distinct += 1
                    key = self.keys[symbol]
                    section = U32.unpack_from(key)[0]
                    n = len(key)-4
                    header = REC.pack(section, n)
                    # Avoid retaining a second copy of very large keys.
                    note = key[4:] if n <= 128 else None
                    item = fields[symbol] = (section, note, header + note if note is not None else header)
                section, note, framed = item
                if note is None:
                    note = self.keys[symbol][4:]
                    sha.update(framed)
                    if ordered is not None:
                        ordered.update(framed)
                    framed = note
                size += REC.size + len(note)
                require(size <= self.expected, 'raw extent')
                sha.update(framed)
                if ordered is not None:
                    ordered.update(framed)
                if visitor is not None:
                    visitor(section, note)
            rows += count
        require(size == self.expected and rows == self.rows and distinct == len(self.keys), 'record extent')
        result = sha.digest()
        if digest is not None:
            require(result == digest, 'record digest')
        self.verified = True
        return result

    def record_at(self, i):
        require(self.verified, 'unverified view')
        if type(i) is not int or not 0 <= i < self.rows:
            raise IndexError('ordinal')
        page, local = divmod(i, self.stride)
        key = self.keys[id_at(self.page(page), local, self.width)]
        return U32.unpack_from(key)[0], key[4:]

    def audit(self):
        require(self.verified, 'unverified view')
        return dict(rows=self.rows, explicit_ids=self.rows, bits_per_id=self.width,
                    logical_id_bits=self.rows * self.width,
                    packed_id_bytes=sum((self.page_count(p) * self.width + 7) // 8 for p in range(self.pages)),
                    stored_page_bytes=len(self.data), directory_bytes=len(self.directory),
                    dictionary_bytes=self.dictionary_size, payload_bytes=len(self.wire))


def decode(wire, expected):
    return decode_view(View(wire, expected))


def decode_view(view):
    expected = view.expected
    out = bytearray()
    # Separate sequential bit accumulator rather than direct ordinal extraction.
    for page in range(view.pages):
        data = view.page(page)
        acc = bits = pos = 0
        for _ in range(view.page_count(page)):
            while bits < view.width:
                require(pos < len(data), 'short ID stream')
                acc |= data[pos] << bits
                pos += 1; bits += 8
            symbol = acc & ((1 << view.width) - 1)
            acc >>= view.width; bits -= view.width
            require(symbol < len(view.keys), 'ID range')
            key = view.keys[symbol]
            n = len(key) - 4
            require(len(out) + 8 + n <= expected, 'inverse budget')
            out += key[:4] + U32.pack(n) + key[4:]
        require(pos == len(data) and acc == 0, 'ID termination')
    require(len(out) == expected, 'inverse extent')
    view.verify(hashlib.sha256(out).digest())
    return bytes(out)


def candidates(raw, strides=STRIDES):
    return build_candidates(raw, strides, View, stored)


def collect_ids(raw):
    """Preserve first-use dictionary order and append one ID per input record."""
    require(0 < len(raw) <= MAX, 'source extent')
    pos = 0; keys = []; lookup = {}; ids = array('H')
    while pos < len(raw):
        require(len(raw) - pos >= 8, 'short record')
        section, n = REC.unpack_from(raw, pos); pos += 8
        require(0 < n <= NOTE and n <= len(raw) - pos, 'note extent')
        key = U32.pack(section) + raw[pos:pos + n]; pos += n
        if key not in lookup:
            if len(keys) == 4096:
                return None
            lookup[key] = len(keys); keys.append(key)
        ids.append(lookup[key])
    return keys, ids


def build_candidates(raw, strides, view_type, compressor):
    require(0 < len(raw) <= MAX, 'source extent')
    strides = tuple(strides)
    require(bool(strides) and len(set(strides)) == len(strides) and all(s in view_type.strides for s in strides), 'stride search')
    parsed = collect_ids(raw)
    if parsed is None:
        return []
    keys, ids = parsed
    k = len(keys); width = max(1, (k - 1).bit_length())
    dictionary = b''.join(U32.pack(len(key)) + key for key in keys)
    dm, stored_dict = compressor(dictionary)
    digest = hashlib.sha256(raw).digest(); result = []
    for stride in strides:
        data = bytearray(); directory = bytearray(U32.pack(0))
        for start in range(0, len(ids), stride):
            page = pack_ids(ids[start:start + stride], width)
            mode, body = compressor(page)
            data.append(mode); data.extend(body); directory.extend(U32.pack(len(data)))
        wire = HEAD.pack(view_type.magic, width, dm, k, len(ids), stride, len(dictionary), len(stored_dict), len(data)) + stored_dict + directory + data
        if len(wire) > MAX:
            continue
        v = view_type(wire, len(raw)); v.verify(digest)
        require(decode_view(view_type(wire, len(raw))) == raw, 'inverse mismatch')
        result.append((bytes(wire), dict(v.audit(), stride=stride, distinct=k)))
    return result
