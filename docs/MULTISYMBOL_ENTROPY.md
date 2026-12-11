# v0.87 — multialphabet direct symbol entropy

Tag 41 is research only, not a production codec. It extends the
binary tag 40 approach to 3..256 distinct exact section+note keys.
Every record contributes a symbol and every symbol decodes to one
record in original order. No count-only singleton, multiplicity,
procedural generator or deduplication of original records.

The <BI> outer frame holds the byte codec and decoded body size.
The body starts with <BBIH>: precision (12 or 16), context count
(1 or 4), number of rows and alphabet size. Each context has K u16
positive frequencies summing to 2^precision; models reserve one
count per symbol and allocate the rest by largest remainder with
symbol ordinal tie-breaking. Empty contexts use uniform weights.
Context selection is previous symbol modulo context count, initial
context zero. K exact keys follow in first-use order (u32 size,
section and note bytes). Remaining bytes are a little-endian u32
rANS state and renormalization stream. Both inverse state walks
check complete consumption, final state, normalized model,
first-use order, exact count and bounded output; one uses binary
search over cumulative frequencies, the other a dense lookup
table. They share byte codec libraries and normalization code.
Outer candidates: stored, DEFLATE, bzip2 and raw LZMA2; only shrinking
generic layers retained. The bound is 8 MiB per body/frame, 1 MiB
per note. This is a finite search and not a universal optimum.

The benchmark compares hypothetical whole-file byte counts against
native Absolute for skewed ternary, uniform 64-key, contextual
64-key and uniform 256-key fixtures. It reports actual entropy body
and stream rates only when every note is covered by eligible
blocks. The source count and SHA-256 must agree independently.
No new physical GHX files or production reader changes. CI pending.
Global random ordinal lookup is still outstanding; the current
stream needs sequential decoding within its bounded block.

## v0.86 validated baseline

Workflow 48859868856 passed. For 100k skewed binary notes the
entropy stream/body are 1032/1072 bytes and the complete hypothetical
archive is 1413 bytes against actual Absolute 1828 bytes. For the
single-rare-symbol case the stream/body are 6/46 bytes (0.00048/
0.00368 bits per original note), complete hypothetical archive
378 bytes vs actual 404. Alternating symbols yield 380 vs 403 bytes.
At 20k uniform binary notes no gain: 2881 bytes. These are synthetic
data-dependent measurements and counting-sink predictions, not
released tag-40 files or evidence of external eligibility.
A native implementation and independently validating production
reader are necessary before promotion.
