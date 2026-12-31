import random
import struct
import unittest
import zlib
import ghx_split_entropy_trial as e

def exhaustive(words):
    best = None
    codecs = [zlib.compress, e.ghx_rans.encode, e.ghx_arithmetic.encode,
              e.ghx_split_rans_interleaved.encode, e.ghx_split_rans_context_trial.encode,
              e.ghx_split_rans_order1_trial.encode, e.ghx_split_rans_hybrid_trial.encode,
              e.ghx_split_adaptive_codec.encode]
    for mode in range(6):
        residuals = (e.bitplanes(words) if mode == 4 else e.lifting(words) if mode == 5
                     else e.xor_words(words) if mode == 3 else e.transform(words, mode))
        raw = b"".join(struct.pack("<Q", w) for w in residuals)
        for tag, codec in enumerate(codecs if raw else codecs[:1]):
            if tag == 7 and len(raw) > 4096:
                continue
            frame = bytes([tag, mode])+struct.pack("<I", len(words))+codec(raw)
            if best is None or len(frame) < len(best):
                best = frame
    return best

class PruningTests(unittest.TestCase):
    def test_exact_selection(self):
        rng = random.Random(42)
        for words in ([], [0], [0]*16, list(range(16)), [7, 7, 8]*5,
                      [rng.getrandbits(64) for _ in range(16)]):
            with self.subTest(words=words):
                actual = e.encode(words)
                self.assertEqual(actual, exhaustive(words))
                self.assertEqual(e.decode(actual), words)
