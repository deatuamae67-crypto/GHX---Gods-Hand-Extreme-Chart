"""Fixed-point logistic transforms for reference context models."""
from bisect import bisect_left

# Samples of 65536 / (1 + exp(-k/4)), rounded to nearest integer.
_CURVE = (32768, 36843, 40793, 44511, 47911, 50941, 53581, 55834, 57724, 59287, 60565, 61598, 62428, 63090, 63615, 64030, 64357, 64614, 64816, 64974, 65097, 65194, 65269, 65328, 65374, 65410, 65438, 65459, 65476, 65489, 65500, 65508, 65514, 65519, 65523, 65526, 65528, 65530, 65531, 65532, 65533, 65534, 65534, 65535, 65535, 65535, 65535, 65535, 65536, 65536, 65536, 65536, 65536, 65536, 65536, 65536, 65536, 65536, 65536, 65536, 65536, 65536, 65536, 65536, 65536)

def _sample(k):
    return _CURVE[k] if k >= 0 else 65536 - _CURVE[-k]

def _interpolate(i):
    k, fraction = divmod(i - 2048, 32)
    a, b = _sample(k), _sample(k + 1)
    return max(1, min(65535, a + (b - a) * fraction // 32))

SQUASH = tuple(_interpolate(i) for i in range(4096))
STRETCH = tuple(max(-2047, min(2047, bisect_left(SQUASH, i * 16 + 8) - 2048))
                for i in range(4096))

def squash(log_odds):
    return SQUASH[max(-2047, min(2047, log_odds)) + 2048]

def stretch(probability):
    return STRETCH[max(0, min(65535, probability)) // 16]
