# v0.94 — GHO2 compressed ordinal index research

GHO2 is an alternative research sidecar for existing GHX paged
revisions 3..8. It preserves every GHO1 locator exactly. It is not
a new note codec, archive revision, or replacement for any notes.

## Layout and selection

The 96-byte header has the GHO1 fields and GHO2 magic. Consecutive
pages of at most 256 locators follow. Each page starts with a mode
byte and contains one of the following representations:
0: raw little-endian pairs of u64;
1: DEFLATE of those pairs;
2: canonical unsigned LEB128 deltas of the two monotone columns,
with initial previous values zero independently on each page;
3: DEFLATE of the same delta stream;
4: four u64 values (initial pair and two nonnegative increments)
for an exactly affine metadata page. A singleton affine page has
zero increments. Affine mode applies only to ordinal locators,
not the original note sequence.

Choose the shortest complete page, with byte-order tie breaking.
Decoded raw page extent is at most 4096 bytes; the delta expansion
is bounded by 5120 bytes. Check canonical varints, u64 arithmetic,
monotonicity, exact count, full input consumption and byte extent.

After the pages comes a fixed-width u64 directory of page start
positions and an end sentinel. Its length is derived from the
original note count, stride, and page capacity. Finish with SHA-256
of all bytes after the header and before the digest. The exact size
is 128 + 8*(page_count+1) + sum(stored_page_bytes). Empty index:
136 bytes. GHO1 remains available; tiny or incompressible indexes
can be smaller in GHO1. The benchmark selects the smaller physical
sidecar, not necessarily GHO2. No automatic production selection.

## Access and verification

Full verification independently validates the source, checks file
and ordered-record hashes, checks directory/page boundaries and
the sidecar hash, and compares every expanded locator to the
source block headers. Pages are streamed and only one page is
cached for lookup. Directory offsets are spooled to temporary disk
during creation. No complete index is retained in memory.

After verified opening, calculate the bucket and index page directly.
Read two fixed u64 offsets, decode at most 256 locators on a cache
miss, then scan at most stride physical block headers. The target
block and its record-offset cache use the unchanged GHO1 reader.
The bound is independent of total chart size for fixed stride,
page capacity and block limits. No global note expansion to disk.
Initial verification is linear; returned record length is
output-sensitive. Input files must remain immutable. No thread
safety, signatures, or native/engine integration yet.

## Validation

Tests cover every page mode, multiple-page serialization, empty
archives, bounded decompression and malformed streams, source
identity and verified ordinal parity with GHO1. The workflow adds
actual GHX + sidecar size and lookup benchmarks on 20k/100k notes,
including all directory and digest overhead, and reports the
smaller candidate at a fixed stride. CI pending. The prior
promotion and index gates were still queued at inspection; no
codec-40 promotion or additional production codec. No measured
GHO2 gain or external record-list eligibility is claimed.
