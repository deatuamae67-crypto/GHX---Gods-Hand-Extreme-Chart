# v0.92 — adaptive entropy checkpoint columns

Hypothetical tag 44 preserves the exact tag-40 entropy body and
tag-42/43 header, with a different auxiliary index. No production
dispatch, note-count replacement, or changes to the symbol stream.

For a nonempty index, serialize state, offset relative to the first
four entropy bytes, and preceding symbol (only for context one) as
separate columns. Every column begins with u8 mode and u8 bit width.
The row count is derived from the unchanged stride and note count.
The modes are:
- 0: absolute unsigned values.
- 1: u32 minimum followed by unsigned residuals.
- 2: i64 intercept and i32 slope followed by unsigned residuals;
  value at ordinal j is intercept + slope*j + residual[j].
- 3: u16 vocabulary size, sorted unique u32 vocabulary, then
  fixed-width vocabulary indices, at most 256 distinct values.

Values are packed in little-endian bit order; final padding must
be zero. Width is 0..32 bits. A zero-width residual or vocabulary
index represents redundant CHECKPOINT METADATA ONLY, not notes.
The encoder chooses the shortest complete column including model
metadata; the previous tag-43 candidate remains available and
tag 44 is considered only when strictly smaller. Zero checkpoints
imply zero index bytes.

A verified lookup performs at most three bounded column
extractions and arithmetic or vocabulary lookups, then at most
stride entropy transitions. No preceding checkpoint needs decoding.
This is constant work in the number of checkpoints with fixed
stride, after linear verification of the bounded block. The
verification compares every checkpoint against the sequential
state replay and checks the full original record stream via the
existing independent tag-40 inverse. Python prototype only;
not a new global index or native reader. No external acceptance claim.

An idealized example: 390 checkpoint offsets separated by exactly
17 bytes can use a 14-byte affine column (zero residual bits);
absolute offsets of width 13 would need 636 bytes including the
column header. Actual savings depend on the stream; the state and
context columns and archive framing must also be charged.

Tests exercise each column mode, malformed extents, exact ordinal
lookup, zero-width metadata, and prior-codec fallback. The gate
compares tag 43 and 44 block payloads at equal strides on 20k and
100k notes with verified random queries and separate timings.
Full archive and native random-access benchmarks remain outstanding.
CI pending. At inspection the codec-40 promotion, tag-42 and tag-43
gates were still queued; no merge or engine modification.
