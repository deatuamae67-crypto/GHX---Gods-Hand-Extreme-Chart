import struct
import unittest
from unittest.mock import patch
import zlib
import ghx_rans
import ghx_arithmetic
import ghx_split_rans_interleaved
import ghx_split_rans_context_trial
import ghx_split_rans_order1_trial
import ghx_split_rans_hybrid_trial
from ghx_split_entropy_trial import decode
from ghx_split_transform_trial import xor_words
from ghx_split_temporal import transform
from ghx_split_algebra import bitplanes,lifting

class DirectEntropyTest(unittest.TestCase):
    def test_all_paths(self):
        words=[0,1,1,2**64-1,0,7,9,9,42]
        for mode in range(6):
            residuals=(bitplanes(words) if mode==4 else lifting(words) if mode==5
                       else xor_words(words) if mode==3 else transform(words,mode))
            raw=b"".join(struct.pack("<Q",v) for v in residuals)
            for tag,encoder in enumerate((zlib.compress,ghx_rans.encode,
                    ghx_arithmetic.encode,ghx_split_rans_interleaved.encode,ghx_split_rans_context_trial.encode,ghx_split_rans_order1_trial.encode,ghx_split_rans_hybrid_trial.encode)):
                with self.subTest(mode=mode,tag=tag):
                    block=bytes([tag,mode])+struct.pack("<I",len(words))+encoder(raw)
                    with patch("ghx_split_entropy_trial.zlib.compress",
                               side_effect=AssertionError("unexpected recompression")):
                        self.assertEqual(decode(block),words)
