# v0.138 — alternative DEFLATE encoder research

libdeflate 1.23 is investigated as an optional alternative encoder
for the existing zlib/raw DEFLATE wire modes, not a new codec.
Seven levels (1,3,6,9,10,11,12) are tried in both wrappers.
The component search retains the v0.131 tuned baseline and tries
strictly shrinking single streams, existing default outer codecs
over the best alternative inner streams, and alternative outer
streams over existing default inner streams. Intermediate length
overhead is counted. Maximum input component size 98304 bytes.
All retained alternative single streams and the selected component
are decoded exactly. No chart-level repetition, new note grammar,
or decoder change. No speed claim about libdeflate itself.

## Explicit ID components

Ten synthetic pages, 65536 individually serialized IDs per page.
All component sizes tie the previous tuned baseline (excluding
the mode byte, dictionaries, headers and indexes): 12,12,85,
8192,12,217,65536,1353,33082,2834 bytes for the same fixture
sequence as v0.132. 212 shrinking alternative streams verified;
218 candidate offers including framed pair candidates. No gain
from this search, so it is not added to the explicit-ID encoder.

## Complete GHO3 metadata indexes

The standalone GHO3 writer additionally accepts
compression_search='libdeflate'. It retains the previous tuned
baseline, and considers the alternative zlib streams for existing
page modes 1 and 3. Every selected page undergoes exact inverse
validation. Standard remains the default. No new wire mode or
native decoder change. The optional encoder requires libdeflate.

| Fixture | Stride | Tuned B | Alternate B |
|---|---:|---:|---:|
| empty | 256/1024/4096 | 105 | 105 |
| single block | 256 | 119 | 119 |
| single block | 1024/4096 | 113 | 113 |
| equal blocks | 256 | 508 | 507 |
| equal blocks | 1024 | 205 | 204 |
| equal blocks | 4096 | 130 | 129 |
| variable blocks | 256 | 30200 | 30186 |
| variable blocks | 1024 | 19320 | 19270 |
| variable blocks | 4096 | 13263 | 13244 |
| clustered blocks | 256 | 4785 | 4768 |
| clustered blocks | 1024 | 1227 | 1226 |
| clustered blocks | 4096 | 397 | 396 |

Nine improvements, six byte-identical ties. Aggregate
70695 -> 70590 B, saving 105 B. Largest absolute saving
50 B; single local total writer timings 2.203 -> 5.704 s.
These are complete synthetic metadata indexes, not note
archives. The very small gain and extra encoder work
justify an optional research setting only. The GHXO
wrapper CLI has not been extended to expose this setting.

## Validation

Python 3.13.5, libdeflate 1.23, libzstd 1.5.7, Brotli 1.1.0.
8 component tests (5 previous, 3 new) passed using the
local reproduction of the existing codec functions; 15
standalone index tests (13 previous, 2 new) passed using
that library-loader adapter. Total 23 tests in two suites.
The complete repository cannot be cloned locally due to DNS.
The unchanged native GHO3 reader returned all 454972
requested locator pairs across 15 indexes, at physical
offsets 0 and 4093. The same suite passed under UBSan;
counts are not doubled. Synthetic metadata only, not a
complete archive validation.

Exact tested/published blobs:
- alternate_deflate_research.py 19bc219c5914ce16ce12eb49635214328d8468da
- alternate_deflate_benchmark.py 49d38883c578cd62395d043d32cecba58e7a05ae
- tests/test_alternate_deflate.py 7bf3554800f2780e5060bed29fec65bb8cfb7e0b
- compact_global_ordinal_research.py 900b77e49f52374611249189f589f6d0d3fc445f
- alternate_global_ordinal_benchmark.py a0c834cd57bf26e9daaf5dd3d692f022d68e7899
- tests/test_alternate_global_ordinal.py ba0cba669df20d1868b372275e660346b3e0e9cb
- tests/native_alternate_global_ordinal.py 87e2b62038437d100b85e8fc3a939abaeb301293

The dedicated Linux workflow runs tests, benchmarks and
native parity against the actual repository dependencies.
Windows for this optional backend is not validated. Earlier
full-archive workflows 49005141666 and 49003044127 remained
queued at inspection. No production promotion, new format,
whole-chart improvement, external list approval, or engine
modification is claimed.
