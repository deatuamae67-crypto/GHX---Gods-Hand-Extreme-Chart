import random
import struct
import unittest
import zlib
import ghx_rans
import ghx_arithmetic
import ghx_split_adaptive_codec
import ghx_split_rans_interleaved
import ghx_split_rans_context_trial
import ghx_split_rans_order1_trial
import ghx_split_rans_hybrid_trial
from ghx_split_entropy_trial import encode,decode
from ghx_split_transform_trial import xor_words
from ghx_split_temporal import transform
from ghx_split_algebra import bitplanes,lifting

def exhaustive(words):
    candidates=[]
    for mode in range(6):
        residuals=(bitplanes(words) if mode==4 else lifting(words) if mode==5
                   else xor_words(words) if mode==3 else transform(words,mode))
        raw=b"".join(struct.pack("<Q",v) for v in residuals)
        codecs=(zlib.compress,ghx_rans.encode,ghx_arithmetic.encode,
                ghx_split_rans_interleaved.encode,ghx_split_rans_context_trial.encode,ghx_split_rans_order1_trial.encode,ghx_split_rans_hybrid_trial.encode) if raw else (zlib.compress,)
        if 0 < len(raw) <= 4096:
            codecs += (ghx_split_adaptive_codec.encode,)
        for tag,codec in enumerate(codecs):
            candidates.append(bytes([tag,mode])+struct.pack("<I",len(words))+codec(raw))
    return min(candidates,key=len)

class DedupTest(unittest.TestCase):
    def test_exact_selection(self):
        rng=random.Random(42)
        for words in ([],[0],[1],[0]*64,[7]*64,list(range(64)),
                      [rng.getrandbits(64) for _ in range(64)]):
            actual=encode(words)
            self.assertEqual(actual,exhaustive(words))
            self.assertEqual(decode(actual),words)
