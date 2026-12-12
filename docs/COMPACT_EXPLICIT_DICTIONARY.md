# v0.123 — GHE5 compact explicit dictionaries

GHE5 changes only the dictionary encoding of GHE4, keeping the
28-byte header layout, packed page directory and page bytes intact.
The new magic is GHE5. The dictionary storage-mode byte retains its
GHE4 meaning if bit 7 is clear. If bit 7 is set, the low seven bits
identify the existing generic component codec (including bounded
two-layer modes). The body begins with one transform byte:
0: each first-use key stores unsigned canonical LEB128 section,
   canonical LEB128 note length, and exact note bytes;
1: each first-use key stores section, common prefix length with
   the previous note (initially empty), suffix length and exact
   suffix bytes. All three integers are canonical unsigned LEB128.
   The prefix must be maximal. A zero suffix is permitted for an
   exact repeated note in another section.
If the codec is nonzero, a canonical LEB128 transformed raw length
follows the transform byte, then the compressed transformed bytes.
If codec is zero, the transformed bytes follow the transform byte
directly. The header's raw dictionary length remains the original
canonical u32-length/section/note representation. All varints are
bounded to five bytes and uint32. Transformed length must be
strictly smaller than the original dictionary; restore must consume
all bytes, return exactly the declared raw size and obey the
1 MiB note limit and 8 MiB dictionary/block limits. The inherited
reader verifies uniqueness, first-use order, exact ID count and
the ordered-record SHA-256. Page modes retain their GHE4 meaning;
the new flag is not permitted for page compression.

The encoder compares the exact original GHE4 dictionary with both
transforms in raw or generic-compressed form, including the
transform and length fields. It preserves the original dictionary
if smaller or tied by the mode ordering. A GHE5 payload may tie
GHE4. Neither the order nor the number of logical IDs changes.
No note count, run, prediction or multiplicity instruction is
introduced. This is a standalone research prototype, not tag 54
and not accepted in GHXO v3, which continues to require GHE4.
No C++ reader for GHE5 yet.

## Local validation

16 unittest methods passed (13 earlier explicit profile/audit tests,
3 new methods) on Python 3.13.5 Linux. New tests include 15
fixture/stride combinations, full individual ID comparison, exact
page/directory identity, digest rejection, both forced transforms,
eligible single generic codecs, section integers up to uint32 max,
noncanonical/overflowing varints, truncation and trailing bytes.
Tested and published Git blobs match:
- explicit_id_profile_research.py a8dfd3c6276027d93a10aeaafc763fed26a7f66d
- compact_explicit_dictionary_research.py 4d2d5e18d25b97cc2d942962e56a032747908d73
- tests/test_compact_explicit_dictionary.py 9bd805ff427edc49ef0543ce2885e91b0f980ceb
- compact_explicit_dictionary_benchmark.py 9c9249c4a33d1ca791b2db1acb2fab02763ecc59

Paired complete payload measurements, bytes, same directory and
page data within each pair:

| Fixture | Notes | GHE4 4096 | GHE5 4096 | GHE4 65536 | GHE5 65536 | Dictionary before/after |
|---|---:|---:|---:|---:|---:|---:|
| identical | 100000 | 287 | 285 | 67 | 65 | 12 / 10 |
| alternating | 100000 | 293 | 293 | 73 | 73 | 18 / 18 |
| binary rare | 100000 | 422 | 422 | 225 | 225 | 18 / 18 |
| binary uniform | 100000 | 12613 | 12613 | 12550 | 12550 | 18 / 18 |
| cyclic 4 | 100000 | 351 | 351 | 78 | 78 | 23 / 23 |
| uniform 256 | 100000 | 100327 | 100208 | 100256 | 100137 | 223 / 104 |
| rare 1024 | 100000 | 2140 | 1931 | 1889 | 1680 | 352 / 143 |
| shared-prefix 1024 | 20000 | 5445 | 5199 | 1507 | 1261 | 417 / 171 |

16 paired measurements, 8 improvements and 8 ties; 1,440,000
records across the GHE5 candidates and 3232 checked ordinal queries.
Best absolute dictionary saving 246 B; best relative dictionary
saving 59.375% (352 to 143 B). Smallest payload 65 B for 100000
identical records, 0.0052 bits/note, with 12500 bytes of explicit
IDs before generic compression. These are synthetic block payloads
excluding full archive framing. No universal rate or external
leaderboard eligibility claim. Generic compression does not retain
a separately identifiable physical interval per note.

Reproduce with libzstd/libbrotli available:
    python -m unittest discover -s tests -p test_compact_explicit_dictionary.py -v
    PYTHONPATH=tests python compact_explicit_dictionary_benchmark.py

GHE4 dedicated workflow 48974830472 passed. Previous explicit
archive and native workflows 48978880153 and 48977533754 remain
queued at inspection. GHE5 dedicated Linux workflow newly
configured. No full archive measurement, production registration,
engine or fork changes.

## v0.124 — native GHE5 conformance

ExplicitIdView now recognizes GHE1..GHE5. GHE5 uses the GHE4
packed directory and page codecs unchanged. The new native
dictionary parser accepts bit 7 only for the GHE5 dictionary
mode, validates both transform variants, canonical uint32 LEB128
integers, strict transformed extents, exact dictionary output,
maximum note size and maximal common prefixes. It uses numeric
offsets for references to the previous dictionary note, avoiding
retained pointers during string growth. The original dictionary
uniqueness, first-use order, record digest, page bounds and
ordinal lookup checks remain in force. No new note grammar.

Local C++17 compilation with -Wall -Wextra -Wpedantic succeeded.
The standalone native reader was linked against zlib, bzip2,
liblzma, zstd, Brotli and OpenSSL. Actual test results:
- tests/native_explicit_id.py, 5003 notes per ordinary fixture:
  95 payloads, 19760 exact ordinal queries, 669 rejected cases.
- tests/native_ghe5.py: 55 payloads, 11514 exact ordinal queries,
  408 rejected cases. Both transforms and all six single codecs
  plus raw storage exercised for each transform. 23 shrinking
  ordered codec pairs exercised for transform 0. Owned and
  unaligned mapped reads, maximum uint32 section IDs, repeated
  note bytes in distinct sections, malformed varints, invalid
  prefix, truncated dictionary, invalid transform, wrong digest,
  page transform flag rejection and GHE4 relabeling rejection.
  Fixtures are raw codec records, not all valid full charts.
- Combined totals: 150 payloads, 31274 queries, 1077 rejections.
  These are test operations, not a formal proof or fuzz certification.

Tested and published Git blob IDs:
- native/src/explicit_id_research.cpp 40b9ce81f3c6c7b805cb3fb40d339cafb6ad8440
- native/include/ghx/explicit_id_research.hpp b3815f4538d44bf788790fe96cb067f9585fd53a
- tests/native_ghe5.py d0dd6a6e92e006088ad1a4f66984e469f4a0b5fc

The dedicated native Linux/Windows workflow includes the new
test before GHE1..4 regressions. Run 48981631964 queued at
inspection, as were GHE5 Python 48980669065, previous GHXO v3
48978880153 and reference tests. The standalone reader is not
the complete GHXO integration. GHXO v3 still requires GHE4/tag
54; do not silently relabel GHE5 as GHE4. No production dispatch,
new compression benchmark, full archive result, or engine/fork
modification. External eligibility remains unverified.
