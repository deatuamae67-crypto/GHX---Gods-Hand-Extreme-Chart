"""Experimental selector using existing GHX entropy codecs, not a wire format."""
import struct
import zlib
import ghx_rans
import ghx_arithmetic
import ghx_split_rans_interleaved
import ghx_split_rans_context_trial
import ghx_split_rans_order1_trial
import ghx_split_rans_hybrid_trial
import ghx_split_adaptive_codec
from ghx_split_transform_trial import choose, decode as decode_transform, xor_words, undo_xor, MAX_WORDS
from ghx_split_temporal import transform, inverse
from ghx_split_algebra import bitplanes, lifting
from itertools import islice

def encode(words):
    words = list(islice(words, MAX_WORDS+1))
    if len(words)>MAX_WORDS:
        raise ValueError("block exceeds word budget")
    best = None
    # Minimum payload sizes follow the existing wire headers.
    # Only skip candidates that cannot strictly improve the incumbent.
    minimum = {1: 9, 3: 21, 7: 5}
    seen = set()
    for mode in range(6):
        residuals = bitplanes(words) if mode==4 else lifting(words) if mode==5 else xor_words(words) if mode==3 else transform(words,mode)
        raw = b"".join(struct.pack("<Q",w) for w in residuals)
        if raw in seen:
            continue
        seen.add(raw)
        header = bytes([mode])+struct.pack("<I",len(words))
        codecs = ((0,zlib.compress),(1,ghx_rans.encode),(2,ghx_arithmetic.encode),(3,ghx_split_rans_interleaved.encode),(4,ghx_split_rans_context_trial.encode),(5,ghx_split_rans_order1_trial.encode),(6,ghx_split_rans_hybrid_trial.encode),(7,ghx_split_adaptive_codec.encode)) if raw else ((0,zlib.compress),)
        for tag, compress in codecs:
            if tag == 7 and len(raw) > 4096:
                continue
            if best is not None and tag in minimum and len(best) <= 6 + minimum[tag]:
                continue
            payload = compress(raw)
            if best is None or 6 + len(payload) < len(best):
                best = bytes([tag])+header+payload

    return best

def decode(block):
    if len(block)<6:
        raise ValueError("truncated entropy block")
    tag = block[0]
    if tag == 0:
        return decode_transform(block[1:])
    if tag not in (1,2,3,4,5,6,7):
        raise ValueError("unknown entropy codec")
    count = struct.unpack_from("<I",block,2)[0]
    if not 0<count<=65536 or block[1]>5:
        raise ValueError("invalid transform dimensions")
    codec = (ghx_rans,ghx_arithmetic,ghx_split_rans_interleaved,ghx_split_rans_context_trial,ghx_split_rans_order1_trial,ghx_split_rans_hybrid_trial,ghx_split_adaptive_codec)[tag-1]
    raw = codec.decode(block[6:],count*8)
    if len(raw)!=count*8:
        raise ValueError("invalid residual length")
    mode=block[1]
    words=(v[0] for v in struct.iter_unpack("<Q",raw))
    if mode==4:
        return bitplanes(words,inverse=True)
    if mode==5:
        return lifting(words,inverse=True)
    return list(undo_xor(words) if mode==3 else inverse(words,mode))
