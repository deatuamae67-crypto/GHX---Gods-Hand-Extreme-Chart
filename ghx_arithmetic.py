"""Adaptive binary range coder with four mixed bit-context predictors.

Pure Python reference; bounded model tables and no chart-level commands.
"""
from array import array

MAX = 8 << 20
TOP = 1 << 24
MASK = (1 << 32)-1
TABLE = 1 << 16
TOTAL = 4096


class Model:
    def __init__(self):
        self.prob = [array("H", [2048])*n for n in (256, TABLE, TABLE, TABLE)]
        self.count = [bytearray(n) for n in (256, TABLE, TABLE, TABLE)]
        self.history = 0

    def predict(self, prefix):
        h = self.history
        indexes = (prefix, ((h & 255) << 8) | prefix,
                   (((h & 65535)*257) ^ (prefix*251)) & 65535,
                   (((h & 65535)*40503) ^ ((h >> 16)*509) ^ (prefix*257)) & 65535)
        # Confidence-weighted mixture: unseen contexts have low weight;
        # repeatedly observed contexts gradually acquire more influence.
        weighted = weight = 0
        for i, index in enumerate(indexes):
            w = 1 + self.count[i][index]
            weighted += w*self.prob[i][index]
            weight += w
        return max(1, min(4095, weighted//weight)), indexes

    def update(self, indexes, bit):
        target = 4095 if bit == 0 else 1
        for i, index in enumerate(indexes):
            p = self.prob[i][index]
            # Integer update, rounded toward the target.
            d = target-p
            if d > 0:
                p += (d+31)//32
            elif d < 0:
                p -= (-d+31)//32
            self.prob[i][index] = p
            if self.count[i][index] < 15:
                self.count[i][index] += 1

    def finish_byte(self, value):
        self.history = ((self.history << 8) | value) & 0xFFFFFF


class Encoder:
    def __init__(self):
        self.low = 0
        self.range = MASK
        self.cache = 0
        self.pending = 1
        self.out = bytearray()

    def shift(self):
        lo = self.low & MASK
        carry = self.low >> 32
        if lo < 0xFF000000 or carry:
            self.out.append((self.cache+carry) & 255)
            self.out.extend(bytes([(255+carry) & 255])*(self.pending-1))
            self.cache = lo >> 24
            self.pending = 0
        self.pending += 1
        self.low = (lo << 8) & MASK

    def bit(self, bit, p):
        bound = (self.range >> 12)*p
        if bit:
            self.low += bound
            self.range -= bound
        else:
            self.range = bound
        while self.range < TOP:
            self.range <<= 8
            self.shift()

    def finish(self):
        for _ in range(5):
            self.shift()
        return bytes(self.out)


def encode(data):
    if not 0 < len(data) <= MAX:
        raise ValueError("invalid arithmetic input size")
    model, coder = Model(), Encoder()
    for byte in data:
        prefix = 1
        for shift in range(7, -1, -1):
            bit = (byte >> shift) & 1
            p, indexes = model.predict(prefix)
            coder.bit(bit, p)
            model.update(indexes, bit)
            prefix = prefix*2+bit
        model.finish_byte(byte)
    return coder.finish()


def decode(data, size):
    if not 0 < size <= MAX or len(data) < 5 or data[0] != 0:
        raise ValueError("invalid arithmetic framing")
    code = int.from_bytes(data[1:5], "big")
    range_ = MASK
    if code >= range_:
        raise ValueError("invalid initial arithmetic state")
    pos = 5
    model = Model()
    out = bytearray()
    for _ in range(size):
        prefix = 1
        while prefix < 256:
            p, indexes = model.predict(prefix)
            bound = (range_ >> 12)*p
            bit = int(code >= bound)
            if bit:
                code -= bound
                range_ -= bound
            else:
                range_ = bound
            while range_ < TOP:
                if pos >= len(data):
                    raise ValueError("truncated arithmetic stream")
                range_ <<= 8
                code = (code << 8) | data[pos]
                pos += 1
            if code >= range_:
                raise ValueError("arithmetic state outside interval")
            model.update(indexes, bit)
            prefix = prefix*2+bit
        byte = prefix-256
        out.append(byte)
        model.finish_byte(byte)
    if pos != len(data) or code != 0:
        raise ValueError("invalid arithmetic terminal state")
    return bytes(out)
