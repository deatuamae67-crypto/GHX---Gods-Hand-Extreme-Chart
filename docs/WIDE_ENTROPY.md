# v0.108 — wide alphabet indexed entropy (research tag 49)

Standalone Python standard-library prototype for 257..4096 distinct
exact section/note keys. This isolates alphabet scaling from the
higher-order experiment: a single order-0 model with 16-bit precision,
positive largest-remainder normalized frequencies and a 16-bit symbol
lookup table (65536 entries, 128 KiB). Every source record contributes
one rANS coding transition, no multiplicities or note-generation
instructions. It is not a production codec or GHXO dispatch.

Wire header <IIHBBIIII> (28 bytes): stride, record count, key count,
frequency mode, dictionary mode, frequency stored size, dictionary
stored size, dictionary raw size, entropy stream size. Frequency mode
0 is k-1 u16 frequencies (last inferred), 1 is zlib DEFLATE of those
bytes, 2 is the uniform model (no table bytes). Dictionary is exact
first-use ordered u32 length-prefixed section+note keys, mode 0 raw or
1 zlib DEFLATE. All wire integers little-endian. Stream follows model
and dictionary. Finally floor((rows-1)/stride) <II> checkpoints contain
rANS state and byte offset. Strides 256/1024/4096. All extents bounded
by 8 MiB and dictionary expansion bounded by original raw extent.
Full streaming verification checks canonical first use, normalized
frequencies, state/offset checkpoints, terminal state, raw extent and
SHA-256. Separate cumulative-search inverse recovers every raw record
and verifies the exact source bytes. Warm access is bounded by the
stride, initial verification is linear.

## Local validation

Python 3.13.5 executed the complete standalone module and its three
unit test methods successfully. They exercise 9 alphabet/stride
combinations and invalid digests, malformed extents, model modes and
ineligible alphabets. The exact published source and test Git blob
IDs were compared with local git hash-object results and matched:
- wide_entropy_research.py: 4ac45b4f0969fab2bace90984427494d51ee361d
- tests/test_wide_entropy.py: de7079d3546e837c4c8f6d62688d6166441afb5b

100000-record fixtures (first use of all keys, then uniform random or
strongly skewed to key zero), stride 4096:

| Keys | Distribution | Raw bytes | Payload bytes | Stream bytes | Bits per note |
|---:|---|---:|---:|---:|---:|
| 257 | uniform | 1657131 | 101104 | 100053 | 8.08832 |
| 257 | skewed | 1501981 | 3336 | 2448 | 0.26688 |
| 1024 | uniform | 1691683 | 128157 | 124916 | 10.25256 |
| 1024 | skewed | 1503902 | 6956 | 4381 | 0.55648 |
| 4096 | uniform | 1773198 | 161265 | 149644 | 12.90120 |
| 4096 | skewed | 1513740 | 20870 | 11542 | 1.66960 |

All six fixtures passed exact full reconstruction, streaming digest and
202 ordinal queries each. These are actual complete experimental
payloads, not entire archives or comparisons with optimized Absolute.
Section IDs in these synthetic raw codec fixtures are not constrained
to chart order, so they are not claimed to be valid full GHX charts.

Reproduce from repository root:
    python -m unittest discover -s tests -p test_wide_entropy.py -v
    PYTHONPATH=tests python wide_entropy_benchmark.py --notes 100000

CI Linux/Windows pending. Prior inspected workflows are still queued
and local git ls-remote failed DNS resolution. The standalone tests do
not validate the earlier repository integration or C++ code. Native
tag 49, higher-order wide models, compressed checkpoints, full archive
accounting and production integration remain outstanding. No engine
changes.
