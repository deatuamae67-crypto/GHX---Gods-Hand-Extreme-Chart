"""Experimental lossless temporal transforms, not the v4 wire decoder."""
MASK = (1 << 64) - 1

def transform(words, order=2):
    if order not in (0, 1, 2):
        raise ValueError("unsupported predictor")
    previous = delta = 0
    for word in words:
        if not isinstance(word, int) or not 0 <= word <= MASK:
            raise ValueError("invalid 64-bit word")
        difference = (word - previous) & MASK
        yield word if order == 0 else difference if order == 1 else (difference - delta) & MASK
        previous, delta = word, difference

def inverse(residuals, order=2):
    if order not in (0, 1, 2):
        raise ValueError("unsupported predictor")
    previous = delta = 0
    for residual in residuals:
        if not isinstance(residual, int) or not 0 <= residual <= MASK:
            raise ValueError("invalid residual")
        if order == 0:
            word = residual
        else:
            delta = residual if order == 1 else (delta + residual) & MASK
            word = (previous + delta) & MASK
        yield word
        previous = word
