"""GHE4: packed interior page offsets, preserving GHE3 component bytes."""
import hashlib
import explicit_id_profile_research as e
import extended_explicit_id_research as x

MAGIC = b'GHE4'
STRIDES = x.STRIDES


def pack_offsets(offsets, size):
    width = max(1, (size - 1).bit_length())
    out = bytearray(); acc = bits = last = 0
    for offset in offsets:
        e.require(last < offset < size, 'interior offset')
        acc |= offset << bits; bits += width; last = offset
        while bits >= 8:
            out.append(acc & 255); acc >>= 8; bits -= 8
    if bits:
        out.append(acc)
    return bytes(out)


class View(x.View):
    magic = MAGIC

    def directory_size(self, stored_size):
        e.require(2 <= stored_size <= e.MAX, 'page data extent')
        self.offset_width = max(1, (stored_size - 1).bit_length())
        self.stored_size = stored_size
        return ((self.pages - 1) * self.offset_width + 7) // 8

    def validate_directory(self, stored_size):
        bits = (self.pages - 1) * self.offset_width
        if bits % 8:
            e.require(self.directory[-1] >> (bits % 8) == 0, 'directory padding')

    def offset(self, page):
        e.require(type(page) is int and 0 <= page <= self.pages, 'page offset ordinal')
        if page == 0:
            return 0
        if page == self.pages:
            return self.stored_size
        byte, shift = divmod((page - 1) * self.offset_width, 8)
        n = (shift + self.offset_width + 7) // 8
        return (int.from_bytes(self.directory[byte:byte+n], 'little') >> shift) & ((1 << self.offset_width) - 1)


def compact(wire, expected):
    parent = x.View(wire, expected)
    start = e.HEAD.size + e.HEAD.unpack_from(wire)[7]
    directory = pack_offsets((parent.offset(i) for i in range(1, parent.pages)), len(parent.data))
    result = MAGIC + wire[4:start] + directory + bytes(parent.data)
    v = View(result, expected)
    e.require(v.keys == parent.keys and v.data == parent.data, 'component identity')
    e.require(all(v.offset(i) == parent.offset(i) for i in range(parent.pages+1)), 'directory identity')
    return result


def decode(wire, expected):
    return e.decode_view(View(wire, expected))


def candidates(raw, strides=STRIDES, *, compressor=None):
    digest = hashlib.sha256(raw).digest(); result = []
    for parent, meta in x.candidates(raw, strides, compressor=compressor):
        wire = compact(parent, len(raw)); v = View(wire, len(raw))
        v.verify(digest)
        e.require(decode(wire, len(raw)) == raw, 'inverse mismatch')
        e.require(len(wire) < len(parent), 'directory size regression')
        result.append((wire, dict(v.audit(), stride=v.stride, distinct=len(v.keys),
                                  offset_width=v.offset_width, parent_bytes=len(parent),
                                  parent_directory_bytes=meta['directory_bytes'])))
    return result
