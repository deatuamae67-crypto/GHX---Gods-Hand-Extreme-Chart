"""Reference arithmetic primitive for GHXB Maximum interoperability.

This is not a chart decoder: probabilities must be supplied by a compatible
model. Implicit FF termination is part of the wire convention.
"""
class MaximumRangeReader:
    def __init__(self, payload, *, decision_budget):
        if not isinstance(decision_budget, int) or decision_budget < 0:
            raise ValueError("invalid decision budget")
        self.data = memoryview(payload).cast("B")
        if not len(self.data):
            raise ValueError("empty arithmetic payload")
        self.position = 0
        self.remaining = decision_budget
        self.lower = 0
        self.upper = (1 << 32) - 1
        self.value = int.from_bytes(bytes(self._byte() for _ in range(4)), "big")

    def _byte(self):
        if self.position == len(self.data):
            return 255
        result = self.data[self.position]
        self.position += 1
        return result

    def bit(self, probability):
        if not isinstance(probability, int) or not 1 <= probability <= 65535:
            raise ValueError("probability outside wire range")
        if self.remaining == 0:
            raise ValueError("decision budget exhausted")
        self.remaining -= 1
        boundary = self.lower + ((self.upper - self.lower) * probability // 65536)
        result = int(self.value <= boundary)
        if result:
            self.upper = boundary
        else:
            self.lower = boundary + 1
        while self.lower >> 24 == self.upper >> 24:
            self.lower = (self.lower * 256) % (1 << 32)
            self.upper = (self.upper * 256 + 255) % (1 << 32)
            self.value = (self.value * 256 + self._byte()) % (1 << 32)
        return result

    @property
    def spent(self):
        return self.position == len(self.data)
