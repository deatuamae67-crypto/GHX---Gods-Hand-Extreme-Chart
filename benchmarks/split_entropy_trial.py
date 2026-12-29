"""Run with python -m benchmarks.split_entropy_trial."""
import json
import random
import time
from ghx_split_entropy_trial import encode, decode
from ghx_split_transform_trial import choose

def main():
    rng = random.Random(42)
    n = 4096
    cases = {"grid":[i*505 for i in range(n)],
             "duplicates":[i//64 for i in range(n)],
             "jitter":[i*505+rng.randrange(8) for i in range(n)],
             "random":[rng.getrandbits(64) for _ in range(n)]}
    for name,words in cases.items():
        t=time.perf_counter()
        baseline=choose(words)
        baseline_seconds=time.perf_counter()-t
        t=time.perf_counter()
        block=encode(words)
        encode_seconds=time.perf_counter()-t
        t=time.perf_counter()
        restored=decode(block)
        decode_seconds=time.perf_counter()-t
        if restored!=words or len(block)>len(baseline)+1:
            raise RuntimeError("entropy selection regression")
        print(json.dumps(dict(case=name,words=n,baseline_bytes=len(baseline),
            selected_bytes=len(block),codec=block[0],transform=block[1],
            baseline_seconds=baseline_seconds,encode_seconds=encode_seconds,
            decode_seconds=decode_seconds)))

if __name__=="__main__":
    main()
