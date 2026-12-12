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
