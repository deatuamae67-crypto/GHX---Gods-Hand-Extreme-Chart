# v0.126 — GHE6 compact explicit header

GHE6 replaces only the fixed 28-byte GHE5 header. The new
header contains magic GHE6, u8 dictionary mode, u8 stride
ordinal (0..4 mapping to 256,1024,4096,16384,65536), then
five canonical uint32 LEB128 integers: key count, record
count, original dictionary bytes, stored dictionary bytes,
stored page bytes. The fixed ID width is derived from the
key count as max(1,bit_length(k-1)). The existing bounded
alphabet, row, component, padding and page constraints
apply unchanged. No dictionary or page bytes are changed.
The GHE6 reader parses the compact header directly; it does
not construct an expanded header or raw note array on query.
The separate expand() helper reproduces the exact GHE5 wire.

GHE1..5 keep their original headers and wire formats. New
base reader hooks expose header and dictionary extents
without changing old audit output keys. The GHE6 audit
adds header_bytes. All explicit logical IDs remain unchanged,
including the one-bit singleton representation. This is
metadata compression, not a new note coding or multiplicity
grammar. Generic byte compression still means final physical
bits need not be separately attributable to each note.

## Local validation

19 Python unittest methods passed (17 regressions, two new).
15 new fixture/stride cases, exact original GHE5 wire recovery,
every explicit ID, source digest, byte accounting, malformed
and truncated headers, noncanonical/overflowing varints and
invalid stride/alphabet tests. Seven 100000-note fixtures,
two strides, 14 paired payload measurements and 2828 exact
ordinal queries. All measurements include complete payloads.

| Fixture | GHE5 4096 | GHE6 4096 | GHE5 65536 | GHE6 65536 |
|---|---:|---:|---:|---:|
| identical | 285 | 271 | 65 | 50 |
| alternating | 293 | 279 | 73 | 58 |
| binary rare | 422 | 408 | 225 | 211 |
| binary uniform | 12613 | 12599 | 12550 | 12536 |
| cycle 4 | 351 | 337 | 78 | 63 |
| uniform 256 | 100208 | 100197 | 100137 | 100126 |
| rare 1024 | 1931 | 1921 | 1680 | 1670 |

Headers range 13..18 bytes in the measured fixtures; savings
10..15 bytes per payload. Best is 50 B for 100000 identical
records, 0.004 bits/note, with 12500 B explicit ID sequence
before generic compression. This excludes outer archive
framing and is not a universal compression rate.

Native ExplicitIdView now also parses GHE6, including the
GHE5 dictionary transforms, directly in owned/mapped modes.
Local C++17 compilation with -Wall -Wextra -Wpedantic passed.
Native conformance results:
- GHE6: 21 payloads, 4356 queries, 479 rejected malformed or
  invalid inputs, including short three-row payloads.
- GHE5: 55 payloads, 11514 queries, 408 rejections.
- GHE1..4: 95 payloads, 19760 queries, 669 rejections.
Combined 171 payloads, 35630 queries, 1556 rejections.
These are test operations, not a formal safety proof.

Exact locally tested and published Git blobs:
- explicit_id_profile_research.py 287ef2a86e0654beb7457b272d039cba9a0bb5cc
- layered_explicit_id_research.py 5fc6cf91b91fa3ae5a2144f2d0ba58aaae0788e3
- compact_explicit_header_research.py 5c3654994d4577fe242034cc077088a247993768
- tests/test_compact_explicit_header.py 60ec16e07f1a2da08f24a967dec5c989f9664cf9
- compact_explicit_header_benchmark.py 60f8c8fb20027e50ee0be64db3321f8cb78b7d38
- native/src/explicit_id_research.cpp 39c86f3be538f7958ebca2937ed2f2ab94f12879
- native/include/ghx/explicit_id_research.hpp b0d0c9ee39317fc889ea0158ffe2afec7800cffd
- tests/native_ghe6.py d47868b49f35532aa93967086603862a3dbd5805

Reproduce:
    python -m unittest discover -s tests -p test_compact_explicit_header.py -v
    PYTHONPATH=tests python compact_explicit_header_benchmark.py
    PYTHONPATH=. python tests/native_ghe6.py build/native/ghx-explicit-id-research-test

New dedicated Python workflow 48983621791 and native
workflow 48983602970 were queued at inspection. Previous
GHXO v4 workflow 48982273886 also remained queued. GHE6
is standalone experimental, not registered as a new block
tag or accepted in GHXO v3/v4. Global index and physical
archive overhead remain unchanged. No full repository
integration run, production dispatch, engine modification
or external record-list eligibility claim.
