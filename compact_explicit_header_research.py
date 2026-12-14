"""GHE6: canonical compact header, unchanged GHE5 dictionary and ID pages."""
import hashlib
import explicit_id_profile_research as e
import compact_explicit_dictionary_research as d
from compact_explicit_directory_research import pack_offsets
from extended_explicit_id_research import stored as default_compressor

MAGIC = b'GHE6'
PACKING = ('standard', 'front', 'literal', 'front-literal', 'columns', 'columns-literal')
STRIDES = d.STRIDES
require = e.require


class View(d.View):
    magic = MAGIC

    def read_header(self, wire):
        require(len(wire) >= 11 and wire[:4] == MAGIC, 'compact header extent')
        mode, stride_id = wire[4:6]
        require(stride_id < len(STRIDES), 'compact header stride')
        pos = 6; values = []
        for _ in range(5):
            value, pos = d.read_var(wire, pos)
            values.append(value)
        k, rows, dr, dn, sn = values
        require(1 <= k <= 4096, 'compact header alphabet')
        return (MAGIC, max(1, (k-1).bit_length()), mode, k, rows,
                STRIDES[stride_id], dr, dn, sn), pos

    def audit(self):
        return dict(super().audit(), header_bytes=self.header_size)


def compact(wire, expected):
    parent = d.View(wire, expected)
    _, width, mode, k, rows, stride, dr, dn, sn = e.HEAD.unpack_from(wire)
    header = MAGIC + bytes((mode, STRIDES.index(stride))) + b''.join(
        d.varint(v) for v in (k, rows, dr, dn, sn))
    result = header + wire[e.HEAD.size:]
    v = View(result, expected)
    require(v.keys == parent.keys and v.directory == parent.directory and v.data == parent.data
            and v.width == width and v.rows == rows and v.stride == stride,
            'compact header identity')
    require(len(result) < len(wire), 'header size regression')
    return result


def expand(wire, expected):
    v = View(wire, expected)
    fields, pos = v.read_header(wire)
    return e.HEAD.pack(d.MAGIC, *fields[1:]) + wire[pos:]


def decode(wire, expected):
    return e.decode_view(View(wire, expected))


def candidates(raw, strides=STRIDES):
    digest = hashlib.sha256(raw).digest(); result = []
    for parent, meta in d.candidates(raw, strides):
        wire = compact(parent, len(raw)); v = View(wire, len(raw))
        v.verify(digest)
        require(expand(wire, len(raw)) == parent, 'header inverse mismatch')
        require(decode(wire, len(raw)) == raw, 'record inverse mismatch')
        result.append((wire, dict(v.audit(), stride=v.stride, distinct=len(v.keys),
                                  parent_bytes=len(parent), parent_header_bytes=e.HEAD.size)))
    return result


def direct_candidates(raw, strides=STRIDES, *, compressor=None, packing='standard'):
    """Emit GHE6 directly, with the same bytes as the GHE3→4→5→6 path.

    All supported strides are multiples of eight. Each interior ID page
    starts on a byte boundary even at non-byte-aligned symbol widths.
    Prepare the exact dictionary and packed sequence once per interval.
    Optional storage trials keep the front-coded dictionary and/or positive-
    width ID pages in their existing literal modes for an outer compressor.
    """
    strides = tuple(strides)
    require(strides and all(type(s) is int and s in STRIDES for s in strides)
            and len(set(strides)) == len(strides), 'stride search')
    require(type(raw) is bytes, 'source bytes')
    require(packing in PACKING, 'explicit packing')
    parsed = e.collect_ids(raw)
    if parsed is None:
        return []
    return from_ids(raw, *parsed, strides, compressor=compressor, packing=packing)


def from_ids(raw, keys, ids, strides, *, compressor=None, packing='standard'):
    """Encode already collected keys and IDs. Prove the inverse against raw records."""
    require(0 < len(raw) <= e.MAX and 1 <= len(keys) <= 4096 and 0 < len(ids) <= len(raw)//9,
            'GHE6 source shape')
    require(packing in PACKING and strides and all(s in STRIDES for s in strides), 'GHE6 packing')
    width = max(1, (len(keys) - 1).bit_length())
    packed = e.pack_ids(ids, width)
    dictionary = b''.join(e.U32.pack(len(key)) + key for key in keys)
    compress = default_compressor if compressor is None else compressor
    if packing in ('columns', 'columns-literal'):
        mode, stored = 0, dictionary
    elif packing in ('front', 'front-literal'):
        transformed = b'\x01' + d.transform(keys, 1)
        mode, stored = (d.FLAG, transformed) if len(transformed) < len(dictionary) else (0, dictionary)
    else:
        mode, stored = d.select_dictionary(keys, len(dictionary), compress(dictionary), compress)
    result = []
    for stride in strides:
        require(stride % 8 == 0, 'unaligned ID page')
        step = stride * width // 8
        data = bytearray()
        offsets = []
        for pos in range(0, len(packed), step):
            if pos:
                offsets.append(len(data))
            page = packed[pos:pos + step]
            codec, body = (0, page) if packing in ('literal', 'front-literal', 'columns-literal') else compress(page)
            data.append(codec)
            data.extend(body)
        directory = pack_offsets(offsets, len(data))
        header = MAGIC + bytes((mode, STRIDES.index(stride))) + b''.join(
            d.varint(v) for v in (len(keys), len(ids), len(dictionary), len(stored), len(data)))
        wire = header + stored + directory + data
        if len(wire) > e.MAX:
            continue
        view = View(wire, len(raw))
        # decode_view uses a sequential accumulator and then independently
        # verifies every ID by ordinal, including first use and the digest.
        require(e.decode_view(view) == raw, 'direct GHE6 record inverse')
        require(view.width == width and view.stride == stride and view.rows == len(ids),
                'direct GHE6 identity')
        result.append((wire, dict(view.audit(), stride=stride, distinct=len(keys),
                                  parent_bytes=e.HEAD.size + len(wire) - len(header),
                                  parent_header_bytes=e.HEAD.size)))
    return result
