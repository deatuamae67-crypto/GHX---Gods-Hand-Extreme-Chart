"""Experimental byte fields in one continuous, fixed-memory binary range coder.

The same code path updates encoder and decoder. Arithmetic, table indexing,
log-odds approximation and online training use integer operations only.
"""
from collections import deque


def _log(n):
    # Log2 in sixteenths with linear interpolation between powers of two.
    k = n.bit_length() - 1
    return 16 * (k - 1) + ((16 * n) >> k)


def _sigmoid():
    # 68438 / 65536 approximates 2**(1/16). Mirror around the midpoint.
    odds = 65536
    positive = []
    for _ in range(257):
        positive.append(min(65535, (65536 * odds) // (65536 + odds)))
        odds = (odds * 68438 + 32768) >> 16
    return [65536 - p for p in positive[:0:-1]] + positive


_LOG = [_log(i + 1) for i in range(256)]
_SQUASH = _sigmoid()
_MASK = 0xffffffff
_SLOTS = (1 << 18) - 1


class Coder:
    """Supply a byte to encode or omit it to decode. A field is an integer 0..15."""

    def __init__(self, stream, reading=False, mixed=True):
        self.stream, self.reading, self.mixed = stream, reading, mixed
        self.low, self.high = 0, _MASK
        self.code = int.from_bytes(self._read(4), 'big') if reading else 0
        self.history = [0] * 16
        self.recent = 0
        self.lanes = deque([256] * 32, maxlen=32)
        self.zeros = bytearray(_SLOTS + 1)
        self.ones = bytearray(_SLOTS + 1)
        self.weights = {}

    def _read(self, n):
        data = self.stream.read(n)
        if len(data) != n:
            raise ValueError('truncated range stream')
        return data

    def occurrence(self, lane):
        self.lanes.append(lane if 0 <= lane < 256 else 256)

    def byte(self, field, value=None, *, mask=None):
        if self.reading != (value is None):
            raise ValueError('wrong range coder direction')
        if value is not None and not 0 <= value < 256:
            raise ValueError('byte out of range')
        prev = self.history[field]
        keys = [field]
        if self.mixed:
            keys.extend((prev & 255, prev & 65535, self.recent & 0xffffff, prev))
            if mask is not None:
                # The rank tag has extra contexts from actual prior lanes.
                keys.append(mask)
                keys.extend(self.lanes[-k] for k in (1, 4, 8, 16, 32))
        bases = [((k * 2654435761 + (field * 16 + i) * 2246822519) & _MASK) >> 14
                 for i, k in enumerate(keys)]
        shape = field, len(keys)
        weights = self.weights.get(shape)
        if weights is None:
            weights = self.weights[shape] = [256 // len(keys)] * len(keys)
        lo, hi, code = self.low, self.high, self.code
        zeros, ones = self.zeros, self.ones
        prefix = 1
        for shift in range(7, -1, -1):
            slots = [(base ^ (prefix * 40503)) & _SLOTS for base in bases]
            inputs = [_LOG[ones[k]] - _LOG[zeros[k]] for k in slots]
            if self.mixed:
                score = sum(w * x for w, x in zip(weights, inputs)) >> 8
                prob = _SQUASH[256 + max(-256, min(256, score))]
            else:
                k = slots[0]
                prob = ((ones[k] + 1) << 16) // (ones[k] + zeros[k] + 2)
            # Inclusive intervals. Both symbols retain a nonempty interval.
            mid = lo + (((hi - lo) * prob) >> 16)
            bit = int(code <= mid) if self.reading else (value >> shift) & 1
            if bit:
                hi = mid
            else:
                lo = mid + 1
            while (lo ^ hi) < (1 << 24):
                if self.reading:
                    code = ((code << 8) & _MASK) | self._read(1)[0]
                else:
                    self.stream.write(bytes([lo >> 24]))
                lo, hi = (lo << 8) & _MASK, ((hi << 8) | 255) & _MASK
            if self.mixed:
                # Online, bounded gradient step on the prediction error.
                error = (bit << 16) - prob
                for i, x in enumerate(inputs):
                    step = (x * error + (1 << 17)) >> 18
                    weights[i] = max(-512, min(1024, weights[i] + step))
            target = ones if bit else zeros
            for k in slots:
                if target[k] == 255:
                    zeros[k] >>= 1
                    ones[k] >>= 1
                target[k] += 1
            prefix = 2 * prefix + bit
        value = prefix - 256
        self.low, self.high, self.code = lo, hi, code
        self.history[field] = ((prev << 8) | value) & _MASK
        self.recent = ((self.recent << 8) | value) & _MASK
        return value

    def finish(self):
        if self.reading:
            if self.code != self.low:
                raise ValueError('noncanonical range termination')
        else:
            self.stream.write(self.low.to_bytes(4, 'big'))
