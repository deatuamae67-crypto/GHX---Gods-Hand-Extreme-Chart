"""Run python -m benchmarks.split_decode_backends; synthetic words only."""
import argparse
import json
import random
import statistics
import time
from ghx_split_entropy_trial import encode
from ghx_split_prefetch_trial import decode_blocks

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--blocks", type=int, default=8)
    parser.add_argument("--words", type=int, default=1024)
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    if not (1 <= args.blocks <= 64 and 1 <= args.words <= 4096 and 1 <= args.repeats <= 10):
        parser.error("benchmark dimensions outside budget")
    rng = random.Random(42)
    for name in ("grid", "duplicates", "random"):
        source = [[(i+j*args.words)*505 if name=="grid" else
                   (i+j*args.words)//64 if name=="duplicates" else rng.getrandbits(64)
                   for i in range(args.words)] for j in range(args.blocks)]
        blocks = [encode(words) for words in source]
        sizes = sum(map(len, blocks))
        for workers, backend in ((1,"serial"), (2,"thread"), (2,"process"), (4,"thread"), (4,"process")):
            samples = []
            for _ in range(args.repeats):
                start = time.perf_counter()
                decoded = list(decode_blocks(blocks, workers=workers, backend=backend))
                samples.append(time.perf_counter()-start)
                if decoded != source:
                    raise RuntimeError("decoded record mismatch")
            seconds = statistics.median(samples)
            print(json.dumps(dict(case=name, backend=backend, workers=workers,
                compressed_block_bytes=sizes, words=args.words*args.blocks,
                seconds=seconds, words_per_second=args.words*args.blocks/seconds,
                samples=samples, includes_executor_startup=True, verified=True)), flush=True)

if __name__ == "__main__":
    main()
