# v0.91 — compact entropy checkpoint research

Hypothetical tag 43 uses exactly the same entropy body and header as
tag 42. The auxiliary index is bit-packed instead of storing nine
bytes per checkpoint. No production dispatch or archive revision.
No change to the original symbol count, ordering or duplicate notes.

For a stream of S bytes, with S >= 4, every checkpoint contains
31 bits of rANS state (L <= state < 256*L = 2^31), followed by
bit_length(S-4) bits for the byte offset relative to the initial
four-byte state, and one preceding-symbol bit only if context=1.
The width is derived from the body; no width field is stored.
Entries are packed in little-endian bit order, zero-padded only at
the end. Exact table size is ceil(count * width / 8). State and
offset bounds, exact table extent and padding are checked. Full
verification compares each extracted checkpoint with a sequential
replay and verifies the entire note stream using the independent
tag-40 inverse. The input is copied to immutable bytes before use.

A lookup computes one bit offset and reads a bounded number of bytes
in the fixed-width table, followed by at most stride symbol steps.
Context zero may restore previous-symbol=0 because its model does
not depend on the previous symbol. Full verification remains linear
and materializes one bounded raw block. This is verified block-local
access only, not a global index or direct on-disk native reader.

The offset needs no more than 23 bits under the 8 MiB block limit;
width is at most 55 bits rather than the previous 72. Highly
redundant streams can have much narrower offsets. For example, a
six-byte rANS stream and order-one context use 34 bits/checkpoint.
For 100k notes with stride 4096 (24 checkpoints), the theoretical
index is 102 bytes instead of 216, excluding the unchanged body.
Actual measured results depend on the stream and model.

The gate compares compact indexes with the matched nine-byte
indexes and the best previous candidate at the same stride, measures
verified ordinal lookup latency, and checks original digest, exact
record identity, malformed checkpoints and immutable input behavior.
These are bounded block payload benchmarks, not complete GHX file
sizes. CI pending. Production tag 40 promotion remains queued on
the separate branch at inspection. No engine changes.
