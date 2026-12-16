"""Optional constant-bounded ordinal access to an admitted GHXO v3-v6 file.

The snapshot owns all key bytes and every packed ID slot. No open file,
decompressor or mutable page cache is required once construction finishes.
The byte budget counts the retained binary tables, not Python objects or
temporary memory used during construction. This is an in-memory layout only.
"""
from array import array
from bisect import bisect_right
from dataclasses import dataclass
from struct import Struct

import explicit_id_audit_research as audit
from explicit_id_profile_research import require

BUCKET = 4096
_FRAME = Struct('<QQB')   # dictionary start, packed ID start, width and layout
_U16 = Struct('<H')
_U32 = Struct('<I')
_SHARED_SECTION = 16
_FIXED_KEYS = 32
_SHORT_OFFSETS = 64


@dataclass(frozen=True, slots=True, repr=False, eq=False)
class Snapshot:
    total: int
    blocks: int
    uniform_rows: int
    storage_bytes: int
    record_sha256: str
    _starts: memoryview
    _anchors: memoryview
    _frames: bytes
    _data: memoryview

    def at(self, ordinal):
        """Return (section, read-only view of the exact JSON note), without copying."""
        if type(ordinal) is not int or not 0 <= ordinal < self.total:
            raise IndexError('note ordinal')
        if self.uniform_rows:
            frame, local = divmod(ordinal, self.uniform_rows)
        else:
            # There are at most 4,095 more frame starts within this bucket,
            # even if every physical frame has just one note.
            base = self._anchors[ordinal//BUCKET]
            frame = bisect_right(self._starts, ordinal, base+1, min(self.blocks, base+BUCKET))-1
            local = ordinal-self._starts[frame]
        keys, slots, layout = _FRAME.unpack_from(self._frames, frame*_FRAME.size)
        width = layout & 15
        byte, shift = divmod(local*width, 8)
        offset = slots+byte
        data = self._data
        word = data[offset]
        if width+shift > 8:
            word |= data[offset+1] << 8
            if width+shift > 16:
                word |= data[offset+2] << 16
        symbol = (word >> shift) & ((1 << width)-1)
        shared = bool(layout & _SHARED_SECTION)
        table = keys+4 if shared else keys
        if layout & _FIXED_KEYS:
            step = _U32.unpack_from(data, table)[0]
            key = table+4+symbol*step
            end = key+step
        else:
            offset = _U16 if layout & _SHORT_OFFSETS else _U32
            key = keys+offset.unpack_from(data, table+offset.size*symbol)[0]
            end = keys+offset.unpack_from(data, table+offset.size*(symbol+1))[0]
        section = _U32.unpack_from(data, keys if shared else key)[0]
        return section, data[key if shared else key+4:end]


def build(view, max_bytes):
    """Freeze a fully verified explicit reader while both descriptors are stable."""
    require(type(max_bytes) is int and 0 <= max_bytes < 1 << 64, 'lookup byte budget')
    info = view.audit()
    total, blocks = view.total, view.blocks
    fixed = blocks*(_FRAME.size+8)
    # On-disk dictionary accounting is not a lower bound for the
    # compact in-memory layout. Check every retained allocation separately.
    require(fixed+info['packed_id_bytes'] <= max_bytes, 'lookup byte budget')
    frames = bytearray()
    data = bytearray()
    starts = array('Q')
    require(starts.itemsize == 8, 'lookup table width')
    rows = packed = bits = uniform = 0
    for i in range(blocks):
        tag, count, size, _, payload = view.reader.block_payload(i)
        block = audit.view_for(tag, payload, size, allow_ghe5=view.version >= 4, allow_ghe6=view.version >= 5)
        require(0 < count == block.rows <= total-rows and 1 <= block.width <= 12
                and block.stride % 8 == 0, 'lookup frame geometry')
        if not i:
            uniform = count
        elif count != uniform and (i+1 < blocks or count > uniform):
            uniform = 0
        starts.append(rows)
        base = len(data)
        keys = block.keys
        first = keys[0]
        shared = all(key[:4] == first[:4] for key in keys)
        fixed_keys = all(len(key) == len(first) for key in keys)
        prefix = 4 if shared else 0
        key_bytes = sum(len(key)-prefix for key in keys)
        layout = block.width | (_SHARED_SECTION if shared else 0)
        if fixed_keys:
            layout |= _FIXED_KEYS
            offset = prefix+4
        else:
            short = prefix+2*(len(keys)+1)+key_bytes <= 65535
            if short:
                layout |= _SHORT_OFFSETS
            index = _U16 if short else _U32
            offset = prefix+index.size*(len(keys)+1)
        slots = base+offset+key_bytes
        length = (count*block.width+7)//8
        require(fixed+slots+length <= max_bytes, 'lookup byte budget')
        frames.extend(_FRAME.pack(base, slots, layout))
        if shared:
            data.extend(first[:4])
        if fixed_keys:
            data.extend(_U32.pack(len(first)-prefix))
        else:
            for key in keys:
                data.extend(index.pack(offset))
                offset += len(key)-prefix
            data.extend(index.pack(offset))  # final extent, not an occurrence
        for key in keys:
            data.extend(key[prefix:])
        require(len(data) == slots, 'lookup dictionary extent')
        for page in range(block.pages):
            # All full pages end on a byte boundary. Only the last page
            # can carry padding, which page() validates before returning.
            data.extend(block.page(page))
        require(len(data) == slots+length, 'lookup packed extent')
        rows += count
        bits += count*block.width
        packed += length
    require(rows == total and bits == info['logical_id_bits'] and packed == info['packed_id_bytes'],
            'lookup slot accounting')
    anchors = array('Q')
    if not uniform:
        count = (rows+BUCKET-1)//BUCKET
        require(fixed+len(data)+count*8 <= max_bytes, 'lookup byte budget')
        index = 0
        for first in range(0, rows, BUCKET):
            while index+1 < blocks and starts[index+1] <= first:
                index += 1
            anchors.append(index)
    view._stable()
    cost = len(frames)+len(data)+8*(len(starts)+len(anchors))
    require(cost <= max_bytes, 'lookup byte budget')
    return Snapshot(total, blocks, uniform, cost, info['record_sha256'],
                    memoryview(starts.tobytes()).cast('Q'), memoryview(anchors.tobytes()).cast('Q'),
                    bytes(frames), memoryview(bytes(data)))
