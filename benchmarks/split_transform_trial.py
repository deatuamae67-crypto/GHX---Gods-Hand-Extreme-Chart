"""Run from repository root: python -m benchmarks.split_transform_trial."""
import json
import random
import struct
import time
import zlib
from ghx_split_transform_trial import choose, decode

def main():
    rng = random.Random(42)
    n = 16384
    cases = {
        "grid": [i*505 for i in range(n)],
        "duplicates": [i//64 for i in range(n)],
        "jitter": [i*505+rng.randrange(8) for i in range(n)],
        "random": [rng.getrandbits(64) for _ in range(n)],
    }
    for name, words in cases.items():
        raw = b"".join(struct.pack("<Q", w) for w in words)
        baseline = 5+len(zlib.compress(raw))
        start = time.perf_counter()
        block = choose(words)
        encode_seconds = time.perf_counter()-start
        start = time.perf_counter()
        restored = decode(block)
        decode_seconds = time.perf_counter()-start
        if restored != words or len(block)>baseline:
            raise RuntimeError("transform regression")
        print(json.dumps(dict(case=name,words=n,baseline_bytes=baseline,
            selected_bytes=len(block),mode=block[0],encode_seconds=encode_seconds,
            decode_seconds=decode_seconds)))

if __name__ == "__main__":
    main()
