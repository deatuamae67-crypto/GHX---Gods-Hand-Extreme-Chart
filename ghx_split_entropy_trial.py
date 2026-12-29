"""Experimental selector using existing GHX entropy codecs, not a wire format."""
import struct
import zlib
import ghx_rans
import ghx_arithmetic
from ghx_split_transform_trial import choose, decode as decode_transform

def encode(words):
    baseline = choose(words)
    best = b"\x00" + baseline
    # Compare entropy coding of the selected transform's raw residual bytes.
    raw = zlib.decompress(baseline[5:])
    if raw:
        for tag, codec in ((1,ghx_rans),(2,ghx_arithmetic)):
            candidate = bytes([tag])+baseline[:5]+codec.encode(raw)
            if len(candidate)<len(best):
                best = candidate
    return best

def decode(block):
    if len(block)<6:
        raise ValueError("truncated entropy block")
    tag = block[0]
    if tag == 0:
        return decode_transform(block[1:])
    if tag not in (1,2):
        raise ValueError("unknown entropy codec")
    count = struct.unpack_from("<I",block,2)[0]
    if not 0<count<=65536 or block[1]>5:
        raise ValueError("invalid transform dimensions")
    codec = ghx_rans if tag==1 else ghx_arithmetic
    raw = codec.decode(block[6:],count*8)
    return decode_transform(block[1:6]+zlib.compress(raw))
