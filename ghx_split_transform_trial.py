"""Experimental block selector; no production wire-format changes."""
import struct
import zlib
from ghx_split_temporal import transform, inverse, MASK

from ghx_split_algebra import bitplanes, lifting

MAX_WORDS = 65536

def xor_words(words):
    previous = 0
    for word in words:
        if not isinstance(word, int) or not 0 <= word <= MASK:
            raise ValueError("invalid word")
        yield word ^ previous
        previous = word

def undo_xor(words):
    previous = 0
    for word in words:
        if not isinstance(word, int) or not 0 <= word <= MASK:
            raise ValueError("invalid word")
        previous ^= word
        yield previous

def choose(words):
    from itertools import islice
    words = list(islice(words, MAX_WORDS + 1))
    if len(words) > MAX_WORDS:
        raise ValueError("block exceeds word budget")
    best = None
    for mode in range(6):
        residuals = bitplanes(words) if mode == 4 else lifting(words) if mode == 5 else xor_words(words) if mode == 3 else transform(words, mode)
        raw = b"".join(struct.pack("<Q", w) for w in residuals)
        candidate = bytes([mode]) + struct.pack("<I", len(words)) + zlib.compress(raw)
        if best is None or len(candidate) < len(best):
            best = candidate
    return best

def decode(block):
    if len(block) < 5 or block[0] > 6:
        raise ValueError("invalid block header")
    mode = block[0]
    count = struct.unpack_from("<I", block, 1)[0]
    if count > MAX_WORDS:
        raise ValueError("block exceeds word budget")
    decoder = zlib.decompressobj()
    raw = decoder.decompress(block[5:], count*8+1)
    if len(raw) != count*8 or not decoder.eof or decoder.unused_data or decoder.unconsumed_tail:
        raise ValueError("invalid compressed block")
    words = (v[0] for v in struct.iter_unpack("<Q", raw))
    if mode == 6:
        return restore_matrix(list(words))
    if mode == 4:
        return bitplanes(words, inverse=True)
    if mode == 5:
        return lifting(words, inverse=True)
    return list(undo_xor(words) if mode == 3 else inverse(words, mode))



def restore_matrix(values):
    """Native mode 6. A leading word and any incomplete tail stay verbatim."""
    count = (len(values)-1)//5
    if count < 1:
        raise ValueError("short matrix")
    result = values.copy()
    mask = base = 0
    for j in range(count):
        pos = 1+5*j
        for k in range(5):
            result[pos+k] = values[1+count*k+j]
        entry = result[pos+1]
        if entry:
            if mask or entry >> 32 >= 64:
                raise ValueError("invalid lane group")
            base = (entry >> 32)*32
            mask = entry & 0xffffffff
        elif not j or result[pos] != result[pos-5] or result[pos+3] != result[pos-2]:
            raise ValueError("mask crosses time or section")
        if not mask:
            raise ValueError("missing lane")
        result[pos+1] = base + (mask & -mask).bit_length()-1
        mask &= mask-1
    if mask:
        raise ValueError("unused lanes")
    return result
