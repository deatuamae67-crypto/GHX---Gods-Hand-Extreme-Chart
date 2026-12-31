import struct
import unittest
from unittest.mock import patch
import ghx_split_entropy_trial as entropy
import ghx_split_adaptive_codec as adaptive

class AdaptiveTagTests(unittest.TestCase):
    def test_explicit_tag(self):
        words = [0, 7, 7, (1<<64)-1]
        raw = struct.pack("<4Q", *words)
        frame = bytes([7, 0])+struct.pack("<I", len(words))+adaptive.encode(raw)
        self.assertEqual(entropy.decode(frame), words)

    def test_automatic(self):
        words = [1, 1, 2, 1, 0]*4
        self.assertEqual(entropy.decode(entropy.encode(words)), words)

    def test_budget(self):
        words = [0]*513
        with patch.object(adaptive, "encode", side_effect=AssertionError("budget exceeded")):
            self.assertEqual(entropy.decode(entropy.encode(words)), words)
