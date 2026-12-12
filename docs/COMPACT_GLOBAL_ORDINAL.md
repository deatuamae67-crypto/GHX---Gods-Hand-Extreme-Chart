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

## v0.134 — native GHO3 reader

CompactGlobalOrdinal is an opt-in C++17 reader over a bounded
slice (start, size) of a caller-owned seekable immutable stream.
It parses canonical uint64 varints, verifies all component
extents and directory padding, checks integer addition and
multiplication for overflow, and supports all six page modes.
It reads the exact packed directory offsets directly rather
than expanding the directory. Offset extraction is bounded to
nine bytes, including a possible unaligned 64-bit field.

Before any lookup, verify() requires the independently supplied
source binding (source extent, block and occurrence counts, both
SHA-256 hashes) and a callback yielding every expected locator.
It verifies the complete index hash, exact locator sequence and
bounds, including rejection of missing or extra expected entries.
The caller is responsible for authenticating the actual chart
and providing correct source-derived locators. The index hash
alone is not authentication. It is not safe to mutate the stream
or use it concurrently during or after verification.

A cold metadata query decodes at most 256 locator pairs; the
stored page limit is 4097 bytes and the expanded delta stream
limit is 5120 bytes. The cached page holds at most 256 pairs.
Verification additionally uses a bounded 1 MiB hash buffer.
These are component bounds, not a measured total RSS or chart
query latency. Global chart block lookup is not implemented here.

### Actual local validation

Compiled the exact published C++ sources with GCC 14.2.0,
C++17, -O2 -Wall -Wextra -Wpedantic, zlib and OpenSSL.
Compilation succeeded with no warnings. Four Python GHO3 unit
methods passed again. The cross-language test executed:

- 19 index cases (12 baseline fixture/stride cases, six forced
  page-mode cases and one repeated affine case for corruption tests).
- 360070 exact locator queries, including all generated locators
  at offset zero and embedded at unaligned offset 4093.
- 228 rejection cases: incorrect binding, absent/extra/changed
  expected locators, out-of-range query, truncated or trailing
  bytes, incorrect extent/magic/stride, digest corruption,
  unknown page mode with recomputed digest, invalid padding,
  noncanonical or overflowing affine varints, truncated deltas,
  trailing zlib data and decompression extent violation.
- All six page modes exercised. Source-size field above 2^40
  in every native case. No actual >4 GiB physical index offset
  was tested.

Repeated the entire same native suite under
-fsanitize=undefined -fno-sanitize-recover=all; passed with
no UBSan findings. The counts above describe one run, not
doubled by the sanitizer rerun. These tests are not a formal
safety proof. The fixtures are metadata, not note archives.

Exact tested/published Git blobs:
- native/include/ghx/compact_global_ordinal.hpp b5197cabbafdbdb9323f61b1fdfdb09ddbcf1fb5
- native/src/compact_global_ordinal.cpp ab17f0d84a1718f40d6a26cbc5ddda706e237a3e
- native/tests/compact_global_ordinal_test.cpp bdb59111a7d133ef41b8796cd185d58d15e6add9
- tests/native_gho3.py b1197217650de5d2c19042ac7d2430621985cfc1

Reproduce the standalone local build:
    g++ -std=c++17 -O2 -Wall -Wextra -Wpedantic -I native/include native/src/compact_global_ordinal.cpp native/tests/compact_global_ordinal_test.cpp -lz -lcrypto -o gho3-test
    PYTHONPATH=. python tests/native_gho3.py ./gho3-test

The CMake option GHX_COMPACT_ORDINAL_RESEARCH adds the
ghx-compact-ordinal-research-test target; it is OFF by default.
The full CMake build and Windows tests are configured in workflow
48999707543, queued at inspection. The local verification used
direct compilation, not a complete repository checkout. GHO2
writer equivalence in the real repository also remains pending.
No wire changes, production dispatch, embedded GHXO revision,
whole-chart benchmark, engine/fork change or external approval.
