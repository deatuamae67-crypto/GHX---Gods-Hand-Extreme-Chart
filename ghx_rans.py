"""Static order-0 byte rANS. No note-level operations or external code."""
from collections import Counter
import struct

SCALE = 4096
LOW = 1 << 23
MAX = 8 << 20


def encode(data):
    if not 0 < len(data) <= MAX:
        raise ValueError("invalid rANS input size")
    counts = Counter(data)
    # Reserve one slot per observed symbol, distribute the remainder
    # proportionally, then assign leftover slots by largest remainder.
    free = SCALE - len(counts)
    freq = {b: 1 + c * free // len(data) for b, c in counts.items()}
    leftover = SCALE - sum(freq.values())
    order = sorted(counts, key=lambda b: (-(counts[b]*free % len(data)), b))
    for b in order[:leftover]:
        freq[b] += 1
    table = bytearray(struct.pack("<H", len(freq)))
    starts = {}
    start = 0
    for b in sorted(freq):
        starts[b] = start
        start += freq[b]
        table.extend(struct.pack("<BH", b, freq[b]))
    state = LOW
    stream = bytearray()
    for b in reversed(data):
        f = freq[b]
        while state >= ((LOW >> 12) << 8)*f:
            stream.append(state & 255)
            state >>= 8
        state = (state // f << 12) + state % f + starts[b]
    return bytes(table) + struct.pack("<I", state) + bytes(reversed(stream))


def decode(data, size):
    if not 0 < size <= MAX or len(data) < 9:
        raise ValueError("invalid rANS sizes")
    count = struct.unpack_from("<H", data)[0]
    pos = 2
    if not 1 <= count <= 256 or len(data) < 2+3*count+4:
        raise ValueError("invalid rANS alphabet")
    slots = []
    previous = -1
    for _ in range(count):
        b, f = struct.unpack_from("<BH", data, pos)
        pos += 3
        if b <= previous or not 1 <= f <= SCALE or len(slots)+f > SCALE:
            raise ValueError("invalid rANS frequency")
        previous = b
        slots.extend([(b, f, len(slots))]*f)
    if len(slots) != SCALE:
        raise ValueError("invalid rANS frequency sum")
    state = struct.unpack_from("<I", data, pos)[0]
    pos += 4
    if not LOW <= state < LOW*256:
        raise ValueError("invalid initial rANS state")
    out = bytearray()
    for _ in range(size):
        slot = state & (SCALE-1)
        b, f, start = slots[slot]
        out.append(b)
        state = f*(state >> 12) + slot-start
        while state < LOW:
            if pos == len(data):
                raise ValueError("truncated rANS stream")
            state = (state << 8) | data[pos]
            pos += 1
    if pos != len(data) or state != LOW:
        raise ValueError("invalid terminal rANS state or trailing bytes")
    return bytes(out)
