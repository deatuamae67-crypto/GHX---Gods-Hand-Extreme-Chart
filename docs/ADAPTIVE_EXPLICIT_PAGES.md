# v0.128 — adaptive explicit-ID pages

This is an encoder selection policy, not a new codec or wire
revision. It compares existing GHE4/5/6 candidates permitted by
GHXO v3/v4/v5 respectively, over the requested strides from
256, 1024, 4096, 16384, 65536. The default adaptive search
considers all five. Each candidate is verified against the
ordered record SHA-256. The deterministic rank is complete
payload bytes, maximum packed raw page bytes, stride, then tag.
The rank does not promise optimal compression over all possible
codec configurations, partitions or complete GHXO files.

An optional maximum packed-ID-page byte budget B in 1..98304
filters candidates before compression, using
ceil(min(rows,stride)*width/8). This counts the largest decoded
ID page, not dictionary, native codec scratch space or total
process memory. No eligible stride means explicit failure, not
a fallback. Short blocks may fit a small budget despite a larger
nominal stride. The original fixed-stride defaults are retained.

GHXO build(..., local_stride=None, version=5, max_page_bytes=B)
enables the adaptive policy. A fixed local_stride restricts
the search to that one stride. The byte cap also applies to fixed
mode. The streaming auditor independently counts physical
blocks by stride and reports maximum decoded ID-page bytes.
Before publishing the new archive, the builder compares these
counts and bound to its own accounting. No additional notes,
RLE/count grammar, format version or production codec is added.

## Actual local results

22 unittest methods passed (20 prior explicit-profile tests and
two new tests). The new tests cover deterministic selection in
v3/v4/v5, exact source digest and inverse, individual ordinals,
page budgets, invalid inputs and the audited maximum page size.

Eight 100000-note fixtures, five strides each (40 GHE6 payload
measurements), 1616 selected-payload Python ordinal queries.
Complete payload bytes, excluding outer framing:

| Fixture | 256 | 1024 | 4096 | 16384 | 65536 |
|---|---:|---:|---:|---:|---:|
| identical | 2955 | 832 | 271 | 102 | 50 |
| alternating | 3354 | 840 | 279 | 110 | 58 |
| binary rare | 3090 | 955 | 408 | 271 | 211 |
| binary uniform | 13606 | 12800 | 12599 | 12550 | 12536 |
| cycle 4 | 3359 | 845 | 337 | 129 | 63 |
| uniform 256 | 101327 | 100424 | 100197 | 100139 | 100126 |
| rare 1024 | 5475 | 2690 | 1921 | 1690 | 1670 |
| mixed 256 | 52468 | 50499 | 49798 | 49752 | 49653 |

All unconstrained winners were stride 65536. No new minimum
payload size or compression improvement over that baseline.
Single local search runs took approximately 2.07..2.79 s per
100000-note fixture, not a general performance guarantee.
Selection increases encoder work, without changing the reader.

Four additional actual bounded searches, followed by exact
native C++ owned and mapped queries (1640 queries total):

| Fixture | Cap B | Selected stride | Largest raw page B | Payload B |
|---|---:|---:|---:|---:|
| identical | 512 | 4096 | 512 | 271 |
| binary uniform | 512 | 4096 | 512 | 12599 |
| uniform 256 | 4096 | 4096 | 4096 | 100197 |
| rare 1024 | 4096 | 1024 | 1280 | 2690 |

The uniform 256 case pays 71 bytes (about 0.071%) versus the
unconstrained payload while reducing the decoded ID page from
65536 to 4096 bytes. No claim about total memory or measured
query latency. All outputs verified against source bytes.

Local tested Git blobs, verified against published files:
- adaptive_explicit_pages_research.py 2f509b7278fee76d1680563abb5bae2b5a65c46b
- tests/test_adaptive_explicit_pages.py 3c3490a46f593b29041b0bdb6888c69a6515961e
- adaptive_explicit_pages_benchmark.py a13e05091adc55814ff890ab848f10fdc6706bfe
- explicit_id_audit_research.py 43abb52b0befdcb86248a190e133db464348230d
- tests/native_adaptive_pages.py 843384e45981c512daa10ea11afd4521b786cc93

Reproduce:
    python -m unittest discover -s tests -p test_adaptive_explicit_pages.py -v
    PYTHONPATH=tests python adaptive_explicit_pages_benchmark.py
    PYTHONPATH=. python tests/native_adaptive_pages.py build/native/ghx-explicit-id-research-test

Full archive integration adds an independent page-budget regression,
failure-without-publication checks, and a native benchmark option:
    python explicit_ordinal_benchmark.py --version 5 --notes 6000 --kind unique --local-stride auto --max-page-bytes 2048

This complete archive test has been configured but not executed
locally. The full integration workflow 48986153525, standalone
Python workflow 48986155944 and native workflow 48986283080 were
queued when inspected. The previous full archive gates also
remained queued. No new physical file size, production registration
or external eligibility claim. Standalone native payload tests
used the previously compiled Linux GHE1..6 reader. No engine/fork
modifications.
