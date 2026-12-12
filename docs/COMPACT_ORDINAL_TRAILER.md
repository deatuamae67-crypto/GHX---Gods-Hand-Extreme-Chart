# v0.136 — compact ordinal trailer experiment

The existing GHXO trailer uses 24 bytes: four-byte magic,
uint32 version, uint64 prefix extent and uint64 index extent.
The research-only replacement is canonical uint64 LEB128 of
the index extent, in reversed byte order, followed by ASCII
GHX7. The prefix extent is file size minus index extent and
trailer extent. The marker is experimental; this is NOT a
registered GHXO v7 archive. GHXO v1..6 remain unchanged.

The reader obtains the last 14 bytes, checks the marker, and
consumes the reversed canonical integer from right to left.
The prefix must be at least 60 bytes and the index at least
105 bytes. Arithmetic is checked before subtraction. The
trailer occupies 5..14 bytes, saving 10..19 bytes compared
with the fixed 24-byte trailer. No change to note or index
bytes, no new note coding or repetition grammar.

Python read_extent requires the caller to supply the actual
immutable stream extent. The native file reader independently
checks the physical extent, within signed streamoff range.
The pure native tail parser can test virtual uint64 extents.
The trailer alone establishes framing, NOT content integrity.
The real prefix and GHO3 source binding, record digest, index
digest and all locators must still be independently verified.
A syntactically valid trailer is not evidence of valid notes.

## Actual local verification

Direct C++17 compilation using -O2 -Wall -Wextra -Wpedantic
completed with no warnings. Ten Python methods passed (six
prior GHO3/slice tests and four new trailer tests). The tests
include uint64 boundary values, noncanonical and overflowing
varints, incorrect marker, truncation, invalid extents, a
physical sparse offset of 4 GiB + 4093, and preservation of
synthetic prefix and GHO3 bytes with exact locator verification.

Native/Python parity: 120 accepted and 129 rejected cases.
116 valid virtual uint64 cases and four physical file cases
are included. The same suite passed under UBSan. No counts
are doubled for the sanitizer run. Virtual near-uint64 extents
are not real files, and sparse files are not actual charts.

| Index extent | Trailer bytes | Saved bytes |
|---|---:|---:|
| 105 | 5 | 19 |
| 160 | 6 | 18 |
| 16384 | 7 | 17 |
| 1048576 | 7 | 17 |
| 1073741824 | 9 | 15 |

Exact tested and published Git blobs:
- compact_ordinal_trailer_research.py 9c1973f418d86bed10cf8e9ce104a75ba32b8d5e
- tests/test_compact_ordinal_trailer.py 5269d24ba502c56f2762980505ebe517fab27a68
- native/include/ghx/compact_ordinal_trailer.hpp 69f0ea7cbe26ef89f9352f39afe14308e4d5aee9
- native/src/compact_ordinal_trailer.cpp ea3a63f067ba6ec67e34248267854ecbd0a1ab03
- native/tests/compact_ordinal_trailer_test.cpp ce16ade04d98ecfd35971a4db4260c8a6a337467
- tests/native_compact_trailer.py 6ca068a9e863a358ada44603fc5a1e8614500f61

Reproduce:
    python -m unittest discover -s tests -p test_compact_ordinal_trailer.py -v
    g++ -std=c++17 -O2 -Wall -Wextra -Wpedantic -I native/include native/src/compact_ordinal_trailer.cpp native/tests/compact_ordinal_trailer_test.cpp -o trailer-test
    PYTHONPATH=. python tests/native_compact_trailer.py ./trailer-test

The previous GHXO v6 complete archive workflow 49003044127
and GHO3 workflows 49003037900 and 48999707543 remained
queued at inspection. Local full checkout still fails DNS
resolution. No whole-chart verification, new production codec,
new GHXO wire version, external list approval, or engine/fork
modification is claimed. The prototype is deliberately isolated
until the existing full archive integration is verified.
