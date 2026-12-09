# Exact-window encoder cache (v0.52 development)

The entropy promotion gate found no gain over native Absolute in ten
synthetic comparisons. No experimental tag 31–34 is promoted.
Instead, production writers reuse compression work when consecutive
input windows contain exactly identical serialized bytes and row counts.

Python flat and paged writers use a one-window cache. C++ Writer keeps
one prior raw window and its completed results, or a shared future for
a pending worker. Writer options and model bank are fixed per Writer.
A cache hit requires byte-for-byte equality, not a hash match.
Every input note is still parsed, serialized, counted and independently
validated as before. Every output block frame is written in full, with
its own physical offset and existing SHA-256. No dictionary reference,
multiplicity, new codec or change to the wire specification occurs.

Adaptive segmentation results are deterministic for the same window,
row count and options; reuse does not change the selected partition.
Async publication preserves input order and does not create additional
worker tasks for a consecutive identical window. Memory is bounded by
the existing worker queue plus one cached window and its encoded results.
The cache may add overhead on irregular data and does not promise a
compression-ratio improvement. The native CLI pack flag
--no-block-cache and Python pack(reuse_identical_blocks=False) allow
exact A/B comparisons. No change to ordinary block limits.

Tests compare complete cached and uncached archives, independent record
digests, index modes, adaptive/fixed windows and native workers 1/4.
Timings include parsing, validation and publication, not just compression.
No trillion-note timing extrapolation is certified.

## v0.53 decoded window reuse

Readers and independent validators retain one decoded block, keyed by exact codec, raw extent and compressed bytes; model banks are fixed per archive. Every block still reads and compares its own SHA-256, walks each record, checks applicable section/index constraints and counts, and contributes all bytes to the global digest. The native reader keeps a local owning reference to protect callback lifetime. Independent validators support reuse_decoded_blocks=False. Flat validation now returns the same ordered record SHA-256 field as paged validation. v0.52 reference and 16 other workflows passed, but the native conformance cache test failed on both platforms because the flat validator did not supply record_sha256. This change addresses that missing field; rerun pending.
