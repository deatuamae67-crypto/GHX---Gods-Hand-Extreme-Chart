"""Bounded FNC1 cell import. Counts stay separate from physical cells."""
import struct
import zlib

LIMIT = 1_000_000


def check(ok):
    if not ok:
        raise ValueError("Invalid or unsupported FNC1 stream")


class Stream:
    def __init__(self, data):
        self.data = data
        self.pos = self.left = 0

    def byte(self):
        check(self.pos < len(self.data))
        self.pos += 1
        return self.data[self.pos - 1]

    def var(self):
        value = 0
        for shift in range(0, 64, 7):
            b = self.byte()
            check(shift < 63 or b <= 1)
            value |= (b & 127) << shift
            if b < 128:
                return value
        raise ValueError("Oversized varint")

    def item(self, mask=False):
        get = self.byte if mask else self.var
        if not self.left:
            h = self.var()
            check(h <= 0x7fffffff)
            self.left = (h >> 1) + 1 + (h & 1)
            self.repeat = get() if h & 1 else None
        self.left -= 1
        return self.repeat if self.repeat is not None else get()


def v4(data):
    header = Stream(data)
    cells, groups, total, time, a, b, c = [header.var() for _ in range(7)]
    start = header.pos + 12
    check(groups <= cells <= min(8 * groups, LIMIT))
    check(time < 2**32 and start + a + b + c == len(data))
    streams = []
    for length, crc in zip((a, b, c), struct.unpack_from('<III', data, header.pos)):
        part = data[start:start + length]
        check(zlib.crc32(part) == crc)
        streams.append(Stream(part))
        start += length
    gaps, masks, counts = streams
    rows = []
    for group in range(groups):
        if group:
            time += gaps.item() + 1
        mask = masks.item(True)
        check(time < 2**32 and mask and len(rows) + mask.bit_count() <= cells)
        for lane in range(8):
            if mask & (1 << lane):
                rows.append((time - 2**31, lane, counts.item() + 1))
    check(len(rows) == cells and all(not x.left and x.pos == len(x.data) for x in streams))
    return total, rows


def decode(data):
    check(len(data) >= 5 and data[:4] == b'FNC1' and data[4] in (3, 4, 5))
    if data[4] == 4:
        total, rows = v4(data[5:])
    else:
        check(len(data) >= 17)
        cells, total = struct.unpack_from('<IQ', data, 5)
        offset = 17
        if data[4] == 5:
            check(data[17:29] == struct.pack('<QI', 0, 1) and data[-16:] == bytes(16))
            offset = 29
            data = data[:-16]
        check(cells <= LIMIT and len(data) == offset + cells * 13)
        rows = list(zip(struct.unpack_from(f'<{cells}i', data, offset),
                        data[offset + cells * 4:offset + cells * 5],
                        struct.unpack_from(f'<{cells}Q', data, offset + cells * 5)))
    check(all(lane < 8 for _, lane, _ in rows))
    check(sum(n for _, _, n in rows) == total)
    return rows
