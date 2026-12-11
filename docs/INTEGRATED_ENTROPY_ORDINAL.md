# v0.96 — integrated global/local entropy lookup (GHXO v2)

Experimental GHXO trailer version 2 wraps a research revision-4
layout with optional tag-43/44 indexed entropy blocks and a GHO2
global index. One representation of each block is stored: selected
entropy payload replaces the original payload, not a second copy.
No note generators or multiplicity opcodes. The source archive is
unchanged. Unlike v1, the prefix is rewritten, not byte-identical
to the source archive; only the original ordered records and chart
skeleton are preserved. Initial support: untrained, non-section-
paged input (base revisions 3/4, including grouped versions).
The output does not retain the source temporal index. Not readable
by current production readers and not a production revision.

Construction validates the source independently, considers both
tag-43 and tag-44 candidates at one explicit local stride, and
retains the original payload unless an indexed alternative is
strictly smaller (or explicit force_indexed=True for experiments).
This is a per-block policy, not a guarantee of smaller total files:
all new framing and the GHO2 index are counted in actual output.
The global stride and local stride are independently selectable.

Full verification on opening traverses the research prefix, checks
every block digest, raw record extent, section order, JSON notes,
note count, ordered SHA-256, local checkpoint states and GHO2
locator identity. This uses the existing paged reader for framing
and independently implemented tag-40 inverse for entropy records,
not the unmodified independent full-archive validator for the
research prefix. Source validation uses that independent validator.
The source and index remain bound to the same immutable file.

After verified opening a query locates the physical block using
GHO2, reads the bounded compressed payload, parses its local
checkpoint table, and performs at most local_stride entropy
transitions without expanding the full raw block. Cached local
views reuse the verified payload. Ordinary fallback blocks retain
the existing bounded raw decode/offset cache. Verification on open
does expand bounded blocks; no claim of zero decoding, constant-time
opening, native random access, or global archive certification.
The Python reader copies compressed payloads; it is not mmap or
a direct bit-addressed disk reader. No engine changes.

Tests explicitly disable full raw block decoding and local full
verification during indexed queries, compare ordered bytes to the
source, and exercise fallback and malformed wrappers. CI benchmarks
actual physical bytes and selective lookup at 20k/100k notes with
forced indexed candidates (256 and 4096 local stride), so access
cost and size tradeoffs are visible even if the original is smaller.

Tag 44 research CI passed: at 100k notes and stride 4096, payloads
1204/12664/136/145 bytes (skewed/uniform/rare/alternating), versus
1206/12686/153/156 for tag 43. Best 0.01088 bits/note includes local
metadata, not complete archive. Codec-40 promotion and GHO2/GHXO v1
gates still queued at inspection. New v2 tests pending.
