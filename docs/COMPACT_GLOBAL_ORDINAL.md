# v0.133 — compact global ordinal metadata (GHO3)

GHO3 is a standalone research index, not a note representation and
not yet an embedded GHXO revision. All locators refer to physical
blocks already present in an independently verified immutable archive.
No note count or affine locator instruction can produce note records.
The existing GHO2 and GHXO v1..v5 formats are unchanged.

Wire layout: four-byte magic GHO3, one stride ordinal (0..2 for
256/1024/4096), canonical unsigned LEB128 uint64 total occurrences,
block count, source extent and stored page-data extent; then the
32-byte source-prefix SHA-256 and 32-byte ordered-record SHA-256.
Pages of at most 256 locator pairs follow, using the existing GHO2
page modes 0..4 and an additional affine *metadata* mode 5 with four
canonical uint64 varints (initial block ordinal, initial record
ordinal, and the two increments). Only exact affine locator sequences
are eligible. This mode does not describe or generate notes.

The directory contains just the interior relative page offsets,
packed little-endian at width max(1,bit_length(data_size-1)) for
nonempty data. Both endpoints are implicit, 0 and data_size.
The empty index has no pages or directory. Padding must be zero.
A 32-byte SHA-256 covers the entire preceding index, including its
header. The caller supplies and verifies the source digest, record
digest, counts, extent and all expected locators. A digest is not a
digital signature. The stream must remain immutable and is owned by
the caller. Lookup is forbidden until verification completes.

The writer spools page bytes and interior offsets; it need not hold
all locators in memory. A verified lookup reads at most two packed
offsets of at most nine bytes each and one bounded locator page
(maximum 4097 stored bytes, 256 pairs). Cached lookup indexes the
decoded page directly. Full verification remains linear in the
index extent and locator count. No end-to-end chart lookup latency
or memory benchmark is claimed.

## Actual local measurements

Four unittest methods passed using the standalone Python module.
Tests cover all three strides, empty and multi-page indexes,
64-bit integer and affine fields, invalid bounds, source mismatch,
digest corruption, rehashed malformed pages and directory padding.
The benchmark compares physical GHO3 bytes with GHO2 size calculated
using a reproduced version of its existing exact page selection
and fixed framing formula. The original full GHX checkout remains
unavailable locally because GitHub DNS resolution fails. A separate
repository CI test checks the GHO2 baseline against the actual
GHO2 writer; this cross-check has not yet been executed locally.

| Fixture | Notes represented by source block counts | Stride | GHO2 B | GHO3 B |
|---|---:|---:|---:|---:|
| empty | 0 | 256/1024/4096 | 136 | 105 |
| single block | 100000 | 256 | 181 | 119 |
| single block | 100000 | 1024 | 157 | 113 |
| single block | 100000 | 4096 | 157 | 113 |
| equal blocks | 1048576 | 256 | 645 | 508 |
| equal blocks | 1048576 | 1024 | 261 | 205 |
| equal blocks | 1048576 | 4096 | 165 | 130 |
| variable blocks | 33616793 | 256 | 33369 | 30202 |
| variable blocks | 33616793 | 1024 | 20146 | 19331 |
| variable blocks | 33616793 | 4096 | 13998 | 13766 |

All 12 comparisons improve the index, including the three empty
cases. All 178243 generated metadata locators were compared during
verification and individually queried afterwards. These are synthetic
block-count sequences, not charts containing that many individually
serialized notes. No note payload, GHXO complete file, or actual
source hash was measured by these fixtures. Best relative index
reduction 34.25% (181 -> 119 B); largest absolute reduction 3167 B.

Tested/published blob IDs:
- compact_global_ordinal_research.py c122439bdd8a68f8b09a119fd038770f49546527
- compact_global_ordinal_benchmark.py 764a681314a0db5e4406ea35f981d5ce3e2ab0b2
- tests/test_compact_global_ordinal.py d7f991b106fd68964994ee19a37e8ac4a4d57c01

Reproduce:
    python -m unittest discover -s tests -p test_compact_global_ordinal.py -v
    python compact_global_ordinal_benchmark.py

The dedicated Linux/Windows workflow includes the actual legacy
writer cross-check. Prior complete GHXO integration workflows
remain queued. The standalone GHO3 has no native reader or embedded
wrapper integration yet; no production promotion or external
eligibility claim. No engine/fork modifications.
