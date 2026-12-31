"""Reference probability mixing primitives, not a complete GHXB model."""
from ghx_split_logistic import squash, stretch

class ContextMixer:
    def __init__(self, inputs, contexts, learning_rate, initial_weight=0):
        if not 1 <= inputs <= 24 or not 1 <= contexts <= 65536 or not 1 <= learning_rate <= 255:
            raise ValueError("invalid mixer dimensions")
        self.inputs = inputs
        self.weights = [[initial_weight] * inputs for _ in range(contexts)]
        self.rate = learning_rate
        self.pending = None

    def predict(self, context, log_odds):
        values = tuple(log_odds)
        if self.pending is not None or not 0 <= context < len(self.weights) or not 1 <= len(values) <= self.inputs:
            raise ValueError("invalid mixer prediction")
        if any(not -2047 <= v <= 2047 for v in values):
            raise ValueError("invalid log odds")
        p = squash(sum(v*w for v,w in zip(values,self.weights[context])) // 65536)
        self.pending = context, values, p
        return p

    def observe(self, bit):
        if self.pending is None or bit not in (0, 1):
            raise ValueError("invalid mixer observation")
        context, values, p = self.pending
        error = (bit * 65535 - p) * self.rate // 16
        for i, v in enumerate(values):
            self.weights[context][i] += v * error // 8192
        self.pending = None

class SecondaryEstimator:
    def __init__(self, contexts):
        if not 1 <= contexts <= 65536:
            raise ValueError("invalid context count")
        self.table = [[squash((i-16)*128) for i in range(33)] for _ in range(contexts)]
        self.pending = None

    def predict(self, probability, context):
        if self.pending is not None or not 0 <= context < len(self.table) or not 1 <= probability <= 65535:
            raise ValueError("invalid secondary prediction")
        index, fraction = divmod(stretch(probability)+2048, 128)
        row = self.table[context]
        self.pending = context, index, fraction
        return (row[index]*(128-fraction)+row[index+1]*fraction)//128

    def observe(self, bit, rate):
        if self.pending is None or bit not in (0,1) or not 0 <= rate <= 31:
            raise ValueError("invalid secondary observation")
        context, index, fraction = self.pending
        row = self.table[context]
        target = bit * 65535
        for i, weight in ((index,128-fraction),(index+1,fraction)):
            row[i] += (target-row[i])*weight // (1 << (rate+7))
        self.pending = None
