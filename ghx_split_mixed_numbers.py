"""Mixed integer reference model; chart-level compatibility remains unverified."""
from ghx_split_numbers import ContextTable, mix32, pair
from ghx_split_probability import AdaptiveProbability
from ghx_split_logistic import stretch
from ghx_split_mixing import ContextMixer, SecondaryEstimator

class MixedIntegerReader:
    def __init__(self, bits, contexts):
        if not 1 <= contexts <= 8:
            raise ValueError("invalid number of contexts")
        self.count = contexts
        self.table = ContextTable(bits)
        self.mixer = ContextMixer(contexts + 1, 512, 10, 22000)
        self.secondary = SecondaryEstimator(512)

    def decision(self, reader, contexts, node):
        if len(contexts) != self.count:
            raise ValueError("wrong number of contexts")
        indices = [mix32(pair(c, node)) & self.table.mask for c in contexts]
        features = [stretch(self.table.states[i] >> 16) for i in indices]
        features.append(256)
        group = node if node < 256 else 256 + (mix32(node) & 255)
        p = self.mixer.predict(group, features)
        q = self.secondary.predict(p, group)
        bit = reader.bit((p + 3*q)//4)
        # Re-read state on each update: colliding contexts learn sequentially.
        for i in indices:
            state = self.table.states[i]
            model = AdaptiveProbability(state >> 10, state & 1023)
            model.observe(bit)
            self.table.states[i] = (model.estimate << 10) | model.observations
        self.mixer.observe(bit)
        self.secondary.observe(bit, 6)
        return bit

    def read(self, reader, contexts):
        contexts = tuple(contexts)
        node = 1
        for _ in range(7):
            node = node * 2 + self.decision(reader, contexts, node)
        length = node - 128
        if length > 64:
            raise ValueError("integer exceeds 64 bits")
        if length < 2:
            return length
        value = 1
        for position in range(length-2, -1, -1):
            if length-2-position < 3:
                key = 128 + length*8 + (value & 7)
            else:
                key = pair(0x3000+length, position)
            value = value*2 + self.decision(reader, contexts, key)
        return value
