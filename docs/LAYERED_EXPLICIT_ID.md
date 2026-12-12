# v0.117 — GHE2 layered explicit ID research

GHE2 preserves GHE1's fixed-width, nonempty logical ID for each
source record, dictionary grammar, directory, and exact order.
The header remains 28 bytes, with magic GHE2. The reader also
allows stride 65536 in addition to 256/1024/4096/16384.
GHE1's wire format and validation rules remain unchanged.

Each independently compressed component (dictionary or ID page)
uses mode 0 raw, 1 zlib, 2 raw DEFLATE, 3 bzip2, or 4 raw LZMA2
with a fixed 64 KiB LZMA2 dictionary. A two-layer mode stores
the inner codec in the low nibble, outer in the high nibble,
both nonzero, distinct and from 1..4. The component begins with
a little-endian u32 intermediate extent followed by outer
compressed bytes. Both layers must shrink, including the
intermediate-length field in the outer comparison. Decode in
reverse order; no recursive layers. All component sizes are
bounded by the original raw extent (<=8 MiB), and intermediate
size must be strictly smaller than the final decoded size.
Each decoder requires exact output length, end-of-stream and
no trailing input. The maximum expanded ID page is 98304 bytes
(65536*12/8). Byte codecs may remove redundancy in the ID stream;
there is no guarantee of a separate physical bit interval per
note after compression. The audited property is one explicit
nonempty logical ID per input record prior to compression.

The encoder compares raw plus four single codecs and up to
twelve ordered pairs, allowing only strict shrinkage. This is
a bounded search over the specified codec configurations, not
an exhaustive search over every library setting or page layout.
Warm page access remains arithmetic ID extraction (at most
three bytes) and dictionary lookup. Cold access decodes one
bounded page, which is larger at stride 65536. Opening and
verification remain linear in the records and bytes checked.
No whole-chart expansion is required for a query.

## Actual local tests and benchmarks

Six unittest methods passed (three GHE1 regressions, three
GHE2 tests). The tests exercise single and layered inverses,
bad layers/lengths/modes, invalid digests, exact per-note IDs,
and no same-stride payload regression. Tested/published blobs:
- explicit_id_profile_research.py 6531106fad0af6c18c1084578a2bbb566b239241
- layered_explicit_id_research.py af7991700dd303973b52b266e5cd761b63b5bac1
- tests/test_layered_explicit_id.py 8d690d45e9ba42c67226d4b63a890a45039af21d
- layered_explicit_id_benchmark.py 4138d36997604c59f9eb1be7ea4ec222bbe82640

Seven synthetic 100000-note fixtures, five strides, 35 GHE2
payloads, 7070 exact ordinal queries. Every candidate passes
the sequential inverse and SHA-256. All 28 same-stride
comparisons against GHE1 improved. Complete payload bytes:

| Keys | Input | GHE1 stride 16384 | GHE2 stride 16384 | GHE2 stride 65536 |
|---:|---|---:|---:|---:|
|1|identical|232|187|100|
|2|alternating|247|199|108|
|2|rare|360|312|242|
|2|uniform|12591|12585|12560|
|4|cycle|278|230|125|
|256|uniform|100578|100341|100316|
|1024|rare|4254|2059|1940|

Largest relative same-stride reduction: 51.60% (4254 to 2059).
Layered modes were actually selected for the dictionary in the
256-key and 1024-key cases, and for some 1024-key rare ID pages.
The identical fixture uses 1 bit per logical ID, 12500 packed
ID bytes before generic compression and 100 B total GHE2 payload
at stride 65536 (0.008 bits/note). All sizes exclude the outer
GHX framing; no production Absolute comparison or universal
compression guarantee. Larger page stride trades cold access
latency for reduced framing overhead.

Reproduce:
    python -m unittest discover -s tests -p test_layered_explicit_id.py -v
    PYTHONPATH=tests python layered_explicit_id_benchmark.py

GHE2 remains separate research, no native reader or production
registration. Cross-platform CI is newly configured; previous
native tag-53 gates remain pending. External record-list
eligibility is not established. No engine or fork changes.
