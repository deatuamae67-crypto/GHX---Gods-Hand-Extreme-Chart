"""GHE6: canonical compact header, unchanged GHE5 dictionary and ID pages."""
import hashlib
import explicit_id_profile_research as e
import compact_explicit_dictionary_research as d

MAGIC = b'GHE6'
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
