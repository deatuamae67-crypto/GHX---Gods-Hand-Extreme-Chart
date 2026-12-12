# v0.111 — sparse-context wide entropy research (tag 51)

Tag 51 combines a 257..4096-key first-use dictionary with one rANS
transition per source record, 16-bit precision and 4 or 16 contexts.
It is an isolated standard-library prototype, not a production codec
or GHXO dispatch. No note multiplicities or procedural generation.
History is zero initially and updated for each decoded symbol:
    history = ((history << 2) | (symbol & 3)) & (contexts-1)

Unlike tags 45..50, zero frequencies are permitted for unobserved
symbol/context pairs. Every active model sums to 65536; an unused
context has no active symbols and may never be entered when decoding
a record. A single active symbol can have frequency 65536, serialized
as frequency minus one. This remains entropy coding, not individually
delimited nonempty binary codewords.

The little-endian 34-byte header <IIHBBBBIIIII> contains stride, rows,
key count, context order (1/2), model codec (0 raw/1 zlib), dictionary
codec (0 raw/1 zlib), reserved zero, stored and raw model lengths,
stored and raw dictionary lengths and stream length. Each model
contains u16 active count then sorted <HH> pairs (symbol, frequency-1).
The exact first-use dictionary is the tag-49 u32 length-prefixed key
sequence. Both metadata components independently select the smaller
raw or zlib representation. The continuous rANS stream follows.
The packed checkpoint table stores 31 state bits, bit_length(stream
length minus four) offset bits, and 2 or 4 history bits per entry.
Strides: 256/1024/4096. Unused high padding must be zero.

Model expansion is limited to contexts*(2+4*k), at most 262176 bytes.
Dictionary expansion is bounded by the original raw block extent,
at most 8 MiB. Dense 16-bit lookup slots take at most 2 MiB (on
platforms with 2-byte unsigned short), excluding other metadata.
Streaming verification checks exact first use, observed counts,
canonical sparse normalization, every checkpoint, state termination,
raw byte extent and SHA-256. A separate cumulative-search inverse
checks exact raw records. Once verified, each ordinal requires at most
stride transitions; initial verification remains linear. No native
implementation or stable format revision.

## Local validation

Three unittest methods passed, including 24 alphabet/distribution/
stride/order combinations, single active symbol and unused context,
invalid digests, ineligible alphabets and malformed extents. Published
source and test Git blobs match the locally tested files:
- wide_context_entropy_research.py: 8b7ba961870ef3ea13f15d269b36df686b75a4ad
- tests/test_wide_context_entropy.py: 7526a9907492f8facadbf8bf7dd71cb297ce89c1

Twelve synthetic fixtures of 100000 notes each passed complete
candidate reconstruction, streaming SHA-256 and 202 random/boundary
queries on the best tag-51 candidate at stride 4096 (2424 queries).
Actual tag-51 payload bytes (all components included):

| Keys | Uniform | Skewed | Contextual | Order 2 |
|---:|---:|---:|---:|---:|
|257|103369|3870|76539|77519|
|1024|136567|8276|104945|108336|
|4096|192855|23536|143799|156161|

The uniform and skewed inputs match the preceding tag-50 benchmark
fixture construction. Tag 50 wins all six of those comparisons:
101027/3271, 128086/6894, 161194/20808 bytes respectively. For the new
contextual fixtures, comparison with tags 49/50 on identical data is
specified in the CI benchmark; no measured relative gain is asserted
before it runs. The lower stream size alone does not ensure a smaller
payload. The standalone benchmark is not an optimized Absolute profile
comparison, and the synthetic section order is not a full chart.
Candidate selection in the benchmark retains earlier tags when smaller;
GHXO selection has not yet been modified.

## Prior gates

Ordinal identity regression 48965240198 passed on all four
Windows/Linux Python 3.10/3.12 combinations. Integrated Python wide
GHXO 48965522496 passed. Native indexed 48965515455, native ordinal
48965518589 and full reference 48965522506 remained queued at
inspection. New comparative workflow 48966589399 queued.

Reproduce:
    python -m unittest discover -s tests -p test_wide_context_entropy.py -v
    PYTHONPATH=tests python wide_context_entropy_benchmark.py --notes 100000

No engine or fork changes.
