# Codec 19 — cross-field prediction and compressed manifest (v0.15)

## Codec 19

A bounded lane-conditioned extension of the original five-column transform.
The payload starts with one u8 mode (0..3), then canonical unsigned LEB128
row count. Five directory entries follow in section/time/lane/sustain/suffix
order. Each is u8 byte codec, canonical unsigned LEB128 decoded size and
stored size. The payloads follow sequentially. Allowed byte codec IDs
0,1,2,3,7,9,12,13 are unchanged from prior column directories. Each stream
has at least one token per row; decoded size >= rows, 0 < stored <= decoded,
and total decoded sizes plus 24 <= 8 MiB. No trailing bytes allowed.

Section delta, lane predictor, suffix and numeric literal rules follow
the v0.2 column format. Unlike that format, decode the lane token before
timestamp and sustain for each row. Compute context h initially zero,
h=(31*h+b) mod 16 for each unsigned byte b of the exact lane token.
Separate timestamp and sustain predictors have sixteen independent states,
each with the existing thirteen decimal scales. Hash collisions simply
share a predictor state, without loss of information. All states start
at zero. Timestamp order = 1+(mode & 1); sustain order=(mode>>1)&1.
The numeric predictor rules, coefficient bound and literal fallback
are unchanged. Lanes and sections retain global predictors. Restore
each individual original record in its original order, checking sizes,
exact stream exhaustion, section bounds and the outer block hash.

The encoder tests four modes and selects independent byte codecs for
the five streams. The Absolute profile retains earlier candidates and
only selects codec 19 when smaller and exactly reversible. v14-absolute
freezes the previous search. The native and Python candidate policies
can differ. This is conditional prediction of numeric fields given lane,
not a new model of entire notes or a probabilistic cross-field arithmetic
coder. No note multiplicities or procedural generation are introduced.

## Optional compressed manifest

Both GHX container revisions 1 and 2 may use footer magic GHXZ rather than
GHXE. Footer length and fields are identical. In GHXZ, the stored manifest
payload starts with u32 little-endian expanded JSON byte length, followed
by one zlib-wrapped DEFLATE stream. The footer offset/length locate the
stored payload; its SHA-256 covers the entire stored payload, including
the four-byte size. Check the hash before decompression. Stored and
expanded sizes must be positive and within the configured manifest budget (default 64 MiB since v0.17). GHXZ expanded size is additionally limited by its u32 field. Exact output length, one
complete stream and no trailing data are required. The decoded JSON uses
the existing revision-specific schema; all offsets and temporal bounds
retain their original semantics. No changes to block framing or record
counting. GHXE continues to hash and store the original JSON directly.

Python and C++ readers support both footer markers. The Python metadata
command writes a separate archive with unchanged header and blocks, validates
both input and output and publishes through a no-overwrite hard link.
It compresses only if the stored envelope is smaller; --plain restores
the exact original JSON bytes. Source must remain immutable. In v0.15 the
other writers emitted GHXE. Since v0.16 pack, optimizer, editor, index,
THR import and native pack can opt in to GHXZ directly; GHXE remains
the default.
Older readers reject GHXZ; repacking to GHXE does not convert new codecs.
Memory use remains proportional to the expanded manifest. Directory
entry durability after power loss is not guaranteed.

## Benchmark

cross_benchmark.py compares the same explicit synthetic chart in
v14-absolute and Absolute, then compresses the latter's manifest.
The fixture deliberately has lane-specific clocks (not globally sorted
timestamps), so it measures the intended correlation rather than claiming
representative gameplay compression. The ordinary THR comparison remains
separate. Limits and external record-list approval remain unchanged.
