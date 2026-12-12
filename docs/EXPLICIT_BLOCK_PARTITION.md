# v0.139 — streaming explicit block partition policy

No new wire format or note codec. The encoder can preserve source
block boundaries (default) or greedily merge contiguous records across
them while bounding each output raw extent and distinct complete key
count. Every record is parsed and appended individually; a key
includes its section and exact note bytes. This is not a note replay
or deduplication instruction. Input blocks must already be digest
verified. Declared source counts, record extents and limits are checked.
Output is provisional until the input is exhausted and the final
archive is verified. Empty streams are supported. A record exceeding
the chosen target is emitted alone, within the existing maximum note
size plus eight bytes. No claim of total process memory bounds.

The GHXO builder exposes merge_source_blocks=False (default),
raw_target=4 MiB (configurable from 9 B through 4 MiB) and
key_limit=4096 (1..4096). The standalone partition research supports
targets through 8 MiB; the builder retains its previous 4 MiB cap.
The original chunks() remains available. The new selector compares
two complete validated archives, legacy and merged, using actual file
length, and chooses legacy on a tie. Both must match in source record
digest, count and chart metadata; the original source is unchanged.
Only the chosen candidate is published using a hard link. It requires
extra encoding work and temporary disk space. This is not a global
optimum over all possible partitions.

    python select_explicit_partition.py source.ghx output.ghxo --version 6

## Actual local measurements

Five standalone Python tests passed, including 24 combinations of
source span, merge setting, target and key limit (5003 records each),
byte-by-byte reconstruction, SHA-256, default partition parity with
a reproduction of the existing chunks algorithm, count/extent errors
and oversized singleton records.

Eight paired synthetic benchmarks with 100000 notes each. Exact
revision-4 block header lengths computed from the existing writer
layout (one codec byte, two canonical varints, 32-byte SHA-256).
Packed ID lengths computed from exact distinct key counts and widths
for byte-aligned 65536-slot pages. These are NOT compressed GHE
payloads or complete GHXO files. All original ordered-record digests
and occurrence counts matched for both partition policies.

| Fixture | Source rows | Blocks before/after | Header B before/after | Packed ID B before/after |
|---|---:|---:|---:|---:|
| identical | 256 | 391/1 | 14467/39 | 12500/12500 |
| identical | 4096 | 25/1 | 950/39 | 12500/12500 |
| uniform 256 | 256 | 391/1 | 14467/39 | 99980/100000 |
| uniform 256 | 4096 | 25/1 | 950/39 | 100000/100000 |
| unique | 256 | 391/25 | 14467/950 | 100000/149788 |
| unique | 4096 | 25/25 | 950/950 | 149788/149788 |
| sections | 256 | 391/1 | 14467/39 | 25288/75000 |
| sections | 4096 | 25/1 | 950/39 | 29608/75000 |

Merging can substantially reduce framing yet widen identifiers.
Consequently the standalone measurements cannot establish a full
file improvement, and the complete-file selector is opt-in. The
largest raw output block in these cases was 1656898 B. Raw output
limits and vocabulary limits are not total RSS measurements.

Exact tested/published Git blobs:
- explicit_block_partition.py d7e30b89b143cddd4e0e7d4b70db02e7a1a9f488
- tests/test_explicit_block_partition.py 1deeee52f87a63dcdf2810a8b09d19de1d7c3b86
- explicit_block_partition_benchmark.py df5b9d2bb4c1f85bb6b43111f3662cc7a2e294e6

Reproduce:
    python -m unittest discover -s tests -p test_explicit_block_partition.py -v
    python explicit_block_partition_benchmark.py

The full-file integration regression is configured for identical
and unique charts; it requires byte-identical winning files and
exact independent source occurrence audit. This integration test,
the modified full builder and selector were NOT executed locally.
The GitHub checkout still fails DNS resolution. CI run 49008947637
and reference run 49008948226 were queued at inspection; earlier
full archive workflows also queued. No new whole-file compression
minimum, production promotion, external approval, or engine/fork
modification is claimed.
