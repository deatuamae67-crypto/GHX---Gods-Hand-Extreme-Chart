"""Experimental bijections on blocks of unsigned 64-bit words."""
from ghx_split_temporal import MASK

def checked(words):
    from itertools import islice
    values = list(islice(words, 65537))
    if len(values) > 65536 or any(not isinstance(v,int) or not 0 <= v <= MASK for v in values):
        raise ValueError("invalid word block")
    return values

def bitplanes(words, *, inverse=False):
    values = checked(words)
    n = len(values)
    result = [0]*n
    for i in range(n):
        for j in range(64):
            a, b = divmod(j*n+i,64)
            if inverse:
                result[i] |= ((values[a] >> b)&1) << j
            else:
                result[a] |= ((values[i] >> j)&1) << b
    return result

def lifting(words, *, inverse=False):
    values = checked(words)
    n = len(values)
    sizes = []
    while n > 1:
        sizes.append(n)
        n = (n+1)//2
    for n in (reversed(sizes) if inverse else sizes):
        half = (n+1)//2
        if inverse:
            out = [0]*n
            for i in range(n//2):
                d = values[half+i]
                a = (values[i]-(d>>1)) & MASK
                out[2*i:2*i+2] = [a,(a+d)&MASK]
            if n%2:
                out[-1] = values[half-1]
        else:
            out = [0]*n
            for i in range(n//2):
                a,b = values[2*i:2*i+2]
                d = (b-a)&MASK
                out[i],out[half+i] = (a+(d>>1))&MASK,d
            if n%2:
                out[half-1] = values[n-1]
        values[:n] = out
    return values
