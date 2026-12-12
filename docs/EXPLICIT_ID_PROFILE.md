# v0.116 — explicit ID profile research (GHE1)

This separate experimental profile prioritizes an individually
addressable, nonempty logical codeword for every record *before*
generic byte compression. No run count, note multiplier, prediction
instruction or deterministic context model is used in the record
grammar. Each record contributes exactly w bits, where
w=max(1,ceil(log2(k))) for k distinct exact section/note keys,
1<=k<=4096. Even a single-key alphabet stores a bit for every
occurrence. All duplicate records and order are preserved.

Generic DEFLATE is applied independently to bounded pages of
these explicit ID bytes, only when it reduces the size. It can
remove redundancy from the bitstream; it does not guarantee that
each record has a separate physical bit interval in the final
compressed bytes. The uncompressed ID grammar is the audited
property. No external leaderboard eligibility is asserted.

## Wire and bounds

Little-endian header <4sBBHIIIII>, 28 bytes: magic GHE1,
ID width, dictionary storage mode, key count, record count,
page rows, raw dictionary bytes, stored dictionary bytes,
stored page data bytes. The exact first-use dictionary stores
u32 key length and section u32 + note bytes per key. It uses
raw or bounded zlib. A directory contains pages+1 u32 offsets
relative to the following page data (first zero, last exact
extent). Each page is u8 mode followed by the raw or zlib
compressed little-endian packed ID sequence. Mode 0 raw, 1
DEFLATE. Page strides 256/1024/4096/16384. Each page must
contain exactly ceil(page_rows_actual*w/8) ID bytes after
generic decoding, with zero padding. Every ID is checked against
the key alphabet and first-use order. Raw record and payload
sizes bounded by 8 MiB, note size by 1 MiB. Maximum expanded
ID page is 24576 bytes. No recursive decompression or
unbounded expansion. An external expected raw extent and trusted
ordered record digest are needed for authenticated comparison.

Streaming verification visits each explicit ID, validates exact
raw extent and SHA-256, then allows ordinal access. Warm page
lookup uses arithmetic indexing, at most three bytes of the ID
page, and dictionary lookup (constant number of operations;
copying note bytes costs their length). Cold access decodes
one bounded page, not the whole block or chart. Verification
is linear and the Python implementation retains a bounded
payload copy and dictionary. A separate sequential bit
accumulator compares the exact ordered records against input.
It shares the bounded framing and dictionary reader.

## Local validation

Python 3.13.5: 3 unittest methods passed. 28 test configurations
cover widths 1,2,3,5,9,12 and four page strides (including
singleton and 4096-key cases), comparing every decoded ID
against its input ordinal. Tests reject invalid ID, padding,
directory, mode, digest, truncated/oversized frames and
DEFLATE extent. Benchmarks: 7 synthetic fixtures, 4 strides,
28 payloads of 100000 notes each, 5656 ordinal queries.
Exact Git blobs of the tested and published files:
- explicit_id_profile_research.py 26740e77773da1ca13650c84be6634065e533d8b
- tests/test_explicit_id_profile.py c306a45398f967b2234d66e9cc0f1ffa2bfa3d35
- explicit_id_profile_benchmark.py eb7c08f1023a735e2e8c00754009f1a0677181b5

Measured complete experimental payloads, excluding outer GHX framing:

| Keys | Input | Explicit ID bits/note | Packed ID bytes | Payload stride 4096 | Payload stride 16384 |
|---:|---|---:|---:|---:|---:|
|1|identical|1|12500|520|232|
|2|alternating|1|12500|529|247|
|2|rare|1|12500|655|360|
|2|uniform|1|12500|12681|12591|
|4|cycle|2|25000|608|278|
|256|uniform|8|100000|100668|100578|
|1024|rare|10|125000|4758|4254|

Alternating fixture source SHA-256 matches tag 53 benchmark:
067590aee5a197cecbc32f97555a3750dfd04945be6ba57e560cd59c789e01ff.
GHE1 uses 1 bit per logical ID, with 247-byte payload at stride
16384 (0.01976 bits/note). Tag 53 achieved 90 B at stride 4096
but joint entropy coding has no nonempty individual codeword
guarantee. At identical stride 4096 GHE1 uses 529 B. No
universal sub-bit guarantee. The 256-key uniform fixture also
matches tag 53 source digest. No comparison to production Absolute
or claim about complete physical GHX archives.

Reproduce from repository root:
    python -m unittest discover -s tests -p test_explicit_id_profile.py -v
    PYTHONPATH=tests python explicit_id_profile_benchmark.py

GHE1 is separate research grammar, not a registered GHX codec.
No native integration or stable release. Prior tag-53 native and
global CI runs remained queued at inspection. No engine changes.
