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

## v0.135 — optional GHXO v6 integration

GHXO v6 uses the same revision-4 GHX note prefix as v5,
the GHO3 index, and the same 24-byte GHXO trailer layout
with version 6. It permits exactly the v5 note block tags
54/55/56, with matching GHE4/5/6 magic. No new note codec
or repetition grammar. Older GHXO versions retain GHO2;
v6 requires GHO3. Note selection in v6 uses the v5 policy.
The default writer is still v3. To select the new format:
    explicit_ordinal_research.build(source, destination, version=6)

The Python global view validates all prefix notes and
their ordered digest, computes the actual prefix SHA-256,
and verifies GHO3 against source block counts and every
expected locator before lookup. It delegates global
locator queries to the compact view. The bounded Slice
class now exposes tell() and lives in ordinal_slice.py;
the existing import path is retained for compatibility.

The opt-in native GHXO reader supports v6 under the
existing explicit ordinal build option. It first validates
the physical note prefix and ordered record digest, then
validates GHO3 against a second streaming sequence of
locators derived from physical block headers. The new
index does not determine the expected locator sequence.
The original local GHE lookup and global scan bounds
remain unchanged. Full verification still processes all
notes and is not constant time.

Metadata-only upgrade:
    python upgrade_compact_ordinal.py old-v5.ghxo new-v6.ghxo
This command is designed to copy the original prefix
unchanged, build a GHO3 index with the same stride, fully
verify both archives, cross-check note counts and byte
accounting, and publish only a strictly smaller file.
It retains the original file and rejects an existing
destination. No note encoder is called. Direct v6
encoding need not improve every possible complete file;
the upgrade command explicitly enforces strict shrinkage.

### Actual local verification

The four standalone GHO3 Python tests passed again.
Two new embedded-slice Python tests passed. A synthetic
eight-block locator sequence with 306 entries was
written at actual physical offsets 4093 and 4294971389
(4 GiB + 4093) followed by a 24-byte v6 trailer.
The latter used a sparse POSIX file; it is not a real
4 GiB chart. The index sizes were 157 and 160 bytes
respectively (different source-extent varint lengths).
Python checked every locator and slice-end isolation.
The already compiled C++ GHO3 test returned all 612
locators across the two offsets, with byte-exact results.
The same native checks passed under UBSan. No additional
errors were reported. Counts do not double the UBSan
rerun. These tests use synthetic binding hashes and
metadata, not a fully validated GHX note prefix.

Exact locally tested and published blobs:
- ordinal_slice.py 623f3cc77080acd7eeda8f120d7250f4fb2b295e
- tests/test_gho3_embedded_slice.py 6021219b7a9ffcf02bfc81506745592b65f1d525

The full-file test is configured to compare v5/v6
prefix bytes, direct encoding and metadata-only
upgrade, exact source occurrence audit, all global
locator bucket boundaries, version/index mismatch,
corruption, note-budget and destination rejection,
using 100000 identical and 6000 unique notes. Native
complete archive parity is also configured. These
tests were NOT run locally because a complete repository
checkout remains unavailable (GitHub DNS failure).
The new global C++ integration was not compiled
locally; only the standalone GHO3 reader was tested.
CI 49003037900 (slice/native) and 49003044127
(complete GHXO) were queued when inspected, as were
previous full integration gates. No measured complete
archive improvement, production promotion, external
approval or engine/fork change claimed.

## v0.137 — optional GHO3 zlib parameter search

The GHO3 writer accepts compression_search='tuned'; the
default remains 'standard', preserving existing bytes. In
tuned mode, the existing page candidate remains a baseline.
18 additional zlib parameter configurations are considered
for each of the ordinary raw-locator and delta-locator byte
streams (modes 1 and 3). They vary level, strategy, window
and memory level. Only strict size improvements replace
the current best page. The writer still decodes and compares
each chosen page with its source locators. No new mode,
wire revision, note encoding, or reader change. The full
index size cannot increase: page data shrinks or stays
unchanged, as do the directory bit width and the encoded
page-data extent. In equal-size cases the old bytes remain.

The v6 builder exposes index_search='tuned' separately from
note compression_search. Older versions reject the option.
The v5-to-v6 migration CLI and complete archive benchmark
also expose --index-search tuned. These wrapper changes are
configured for integration testing, not verified locally.

### Actual local results (zlib 1.3.1)

13 Python unittest methods passed (10 previous GHO3/slice/
trailer tests and three new tests). 15 paired index trials
using five synthetic block-count fixtures at three strides:

| Fixture | Stride | Standard B | Tuned B |
|---|---:|---:|---:|
| empty | 256/1024/4096 | 105 | 105 |
| single block | 256 | 119 | 119 |
| single block | 1024 | 113 | 113 |
| single block | 4096 | 113 | 113 |
| equal blocks | 256 | 508 | 508 |
| equal blocks | 1024 | 205 | 205 |
| equal blocks | 4096 | 130 | 130 |
| variable blocks | 256 | 30202 | 30200 |
| variable blocks | 1024 | 19331 | 19320 |
| variable blocks | 4096 | 13766 | 13263 |
| clustered blocks | 256 | 4785 | 4785 |
| clustered blocks | 1024 | 1227 | 1227 |
| clustered blocks | 4096 | 397 | 397 |

Three improvements, twelve byte-identical ties. Aggregate
index bytes 71211 -> 70695 (516 B saved); largest single
reduction 503 B (3.65%). Single local writer timings,
including page inverse validation but not later full index
verification, total 0.548 -> 2.120 s across the 15 cases.
For variable blocks/4096: 0.0364 -> 0.2884 s. This search
has an encoder cost and remains optional. These timings
are not general performance guarantees.

Each of the 227486 locator occurrences was verified and
queried from each policy's index in Python. The unchanged
native reader returned all 454972 requested locator pairs
from the tuned indexes, at offsets zero and 4093. The same
native suite passed under UBSan. No doubled count for the
sanitizer run. These are synthetic metadata indexes, not
complete note archives or source charts. No new whole-file
compression minimum is claimed.

Exact tested/published Git blobs:
- compact_global_ordinal_research.py 8740de6a2466880640b4100f4a2db988d59954db
- tuned_global_ordinal_benchmark.py d42c9e33ad69421c6ebaaa96a8d8070221590a58
- tests/test_tuned_global_ordinal.py c84cc851deaeb8b27e0c18a64166a75c4b532b9c
- tests/native_tuned_global_ordinal.py 17430cc01b5014a5b7f84dcb9fdef0d286336892

Reproduce:
    python -m unittest discover -s tests -p test_tuned_global_ordinal.py -v
    python tuned_global_ordinal_benchmark.py
    PYTHONPATH=. python tests/native_tuned_global_ordinal.py build/native/ghx-compact-ordinal-research-test

CI 49004964249 (GHO3 native/standalone) and 49005141666
(complete GHXO) queued at inspection. Previous full-file
gates remain queued; full checkout locally still fails
DNS resolution. No production promotion, external approval,
engine/fork modifications or registration of a new format.
