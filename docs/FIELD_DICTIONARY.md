# Field dictionary research (v0.79)
Hypothetical ID 36 is not accepted by production readers or emitted by
production writers. Every row has five IDs: section, timestamp, lane,
sustain and exact remaining JSON suffix. No rounding, repeat-count
grammar or procedural note generation. Each column has a first-use
dictionary of length-prefixed byte tokens and a fixed-width bit stream
of one ID per note (minimum one bit). Two modes use direct IDs or XOR
with previous ID; XOR is reversible and still emits one token per row.
All five columns share a bounded byte-compressed body, with raw,
DEFLATE or raw LZMA2 candidates. Body u32 row count, then five columns:
u32 dictionary count, entries (u32 length + exact bytes), packed IDs.
Outer u8 mode, u8 codec, u32 body size. Bit packing is little-endian,
padding zero. Bounds: 8 MiB block/body and 1 MiB note. Two independent
inverses verify count, lengths, first-use order, uniqueness, padding,
and exact original bytes. Research gate counts whole rev4/rev8
serialization including directories and compares to current Absolute
with codec 35; no gains attributed to unchanged blocks. CI fixtures
20k all patterns and 100k identical/stacks/periodic. No size gains
claimed before results. External eligibility remains unassessed.

v0.78: 15 of 16 workflows passed, including sanitizer fuzzing and
distribution. Native conformance failed on both platforms because
the forced-codec fixture generated section ordinals above the two
section skeletons in its shared archive helper. v0.79 gives the helper
an explicit section count and additionally validates the fixture
with the independent archive validator. Native retest pending.

## v0.80 decision

The v0.79 field dictionary gate passed, but no block was replaced in any of the seven tested cases. Current actual best baseline sizes: 20k identical 394 B, stacks 446 B, periodic 445 B, irregular 36535 B; 100k identical 412 B, stacks 514 B, periodic 518 B. Keep tag 36 research-only. The repeated record dictionary gate also passed with codec 35 in native Absolute. See [SHARED_RECORD_DICTIONARY.md](SHARED_RECORD_DICTIONARY.md) for cross-block experiments.
