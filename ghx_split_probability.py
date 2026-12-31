"""Integer probability state for the Maximum reference decoder.

The counter is a 22-bit estimate and a 10-bit observation index.
This primitive alone does not establish wire interoperability.
"""
from dataclasses import dataclass

@dataclass
class AdaptiveProbability:
    estimate: int = 1 << 21
    observations: int = 0

    def __post_init__(self):
        if not 0 <= self.estimate < 1 << 22 or not 0 <= self.observations <= 1023:
            raise ValueError("invalid probability state")

    @property
    def probability(self):
        return max(1, min(65535, self.estimate // 64))

    def observe(self, bit, limit=255):
        if bit not in (0, 1) or not 0 <= limit <= 1023:
            raise ValueError("invalid observation")
        gain = 131072 // (2 * self.observations + 3)
        error = bit * ((1 << 22) - 1) - self.estimate
        self.estimate += error * gain // 65536
        self.observations = min(self.observations + 1, limit)

    def decode(self, reader, limit=255):
        if not 0 <= limit <= 1023:
            raise ValueError("invalid observation limit")
        bit = reader.bit(self.probability)
        self.observe(bit, limit)
        return bit
