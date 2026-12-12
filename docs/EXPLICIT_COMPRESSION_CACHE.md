# v0.130 — encoder-only explicit byte compression cache

The bounded LRU cache memoizes the existing deterministic generic
component compressor within one block selection. Keys use exact byte
equality, values are full (mode, compressed bytes) pairs. Every page
still serializes its own complete component. No cached references,
note repetitions, count expansion, or wire changes. Each input note
is processed and assigned its individual ID as before. All candidates
still undergo the existing verification. The benchmark independently
compares every selected source occurrence.

Default accounted input+output cache bytes: 4 MiB; maximum 64 MiB;
maximum entries 4096. cache_bytes=0 disables retention. Oversized
entries bypass retention. Python objects, codec work memory and
other encoder allocations are additional. Scope is one search,
with fixed codec settings, not shared across blocks.

## Local results

28 unittest methods passed, including two new cache tests covering
exact keys, LRU/bypass, bounds, disabled cache, deterministic selected
bytes and all trial sizes in v3/v4/v5, and independent source parity.

Seven 100000-note fixtures, five strides each, with and without cache.
All selected payloads byte-identical, all trial sizes identical,
700000 selected occurrences compared. Calls count full generic
codec selection invocations, not individual algorithm calls.

| Fixture | Payload B | Calls off | Calls on | Off s | On s |
|---|---:|---:|---:|---:|---:|
| identical | 50 | 534 | 12 | 2.266 | 2.080 |
| alternating | 58 | 534 | 12 | 2.141 | 2.025 |
| binary rare | 211 | 534 | 110 | 2.276 | 2.119 |
| binary uniform | 12536 | 534 | 525 | 2.122 | 2.086 |
| cycle 4 | 63 | 534 | 12 | 2.267 | 2.016 |
| uniform 256 | 100126 | 534 | 525 | 2.413 | 2.517 |
| rare 1024 | 1670 | 534 | 167 | 2.734 | 2.594 |

Total calls 3738 to 1363 (63.54% fewer). Single paired local
elapsed totals 16.219 s to 15.438 s (4.82% lower), including
all candidate generation and verification. Uniform 256 was
4.31% slower. No general timing or total memory guarantee.
Peak accounted cache bytes 15671..1006392. No size improvement.

Tested/published blob IDs:
- explicit_compression_cache.py 768afe6996d1df332a8b50ac66cdc96e74b1426c
- extended_explicit_id_research.py d386fd7e59100069cf281d6b960e1d762171a4e9
- compact_explicit_directory_research.py 0a99311fefe290b0aa6a66e0ddfbf045c33e7540
- compact_explicit_dictionary_research.py 4d875d118f61df5931476739ac3a8a3ab695d88e
- explicit_id_audit_research.py cd0bb5ac2457e1172be8ac33d3b6a92f3bdce755
- adaptive_explicit_pages_research.py 7c6add1efbf782b475c4b19dd295c8731b7c626a
- tests/test_explicit_compression_cache.py dc48091c41e10f41be5cd32a293fb812d8780200
- explicit_compression_cache_benchmark.py dd2dfa809a9a71a75d375a92c5402d3221d7de19

Reproduce:
    python -m unittest discover -s tests -p test_explicit_compression_cache.py -v
    PYTHONPATH=tests python explicit_compression_cache_benchmark.py

The GHXO builder and benchmark expose cache_bytes / --cache-bytes.
A full archive test requires identical v3/v4/v5 physical bytes with
cache on/off and compares all occurrences with source JSON. This
test is configured, not run locally; full checkout unavailable.
CI 48988402540 and 48988402566 queued at inspection. No production
registration, external approval, or engine/fork change.
