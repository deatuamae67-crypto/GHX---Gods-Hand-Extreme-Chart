"""Reference integer model for Maximum streams; not a full chart reader."""
from array import array
from ghx_split_probability import AdaptiveProbability

MASK = (1 << 32) - 1

def mix32(value):
    value &= MASK
    for shift, factor in ((16, 0x7FEB352D), (15, 0x846CA68B)):
        value = ((value ^ (value >> shift)) * factor) & MASK
    return value ^ (value >> 16)

def pair(a, b):
    return mix32(a * 0x9E3779B1 + b + 0x7F4A7C15)

class ContextTable:
    def __init__(self, bits):
        if not 0 <= bits <= 24:
            raise ValueError("context table exceeds reference budget")
        self.states = array("I", [1 << 31]) * (1 << bits)
        self.mask = len(self.states) - 1

    def flag(self, reader, context, limit=255):
        index = mix32(context) & self.mask
        state = self.states[index]
        model = AdaptiveProbability(state >> 10, state & 1023)
        bit = model.decode(reader, limit)
        self.states[index] = (model.estimate << 10) | model.observations
        return bit

class IntegerReader:
    def __init__(self, bits):
        self.table = ContextTable(bits)

    def read(self, reader, context):
        node = 1
        for _ in range(7):
            node = 2 * node + self.table.flag(reader, pair(context, node))
        length = node - 128
        if length > 64:
            raise ValueError("integer exceeds 64 bits")
        if length < 2:
            return length
        value = 1
        for position in range(length - 2, -1, -1):
            if length - 2 - position < 3:
                key = pair(pair(context, 0x1000 + length), value)
            else:
                key = pair(pair(context, 0x2000 + length), position)
            value = 2 * value + self.table.flag(reader, key)
        return value

def unzigzag(value):
    if not 0 <= value <= (1 << 64) - 1:
        raise ValueError("invalid unsigned integer")
    return (value >> 1) ^ -(value & 1)
