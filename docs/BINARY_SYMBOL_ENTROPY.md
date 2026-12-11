# v0.86 — direct binary-symbol entropy research

Tag 40 is hypothetical; production GHX readers do not accept it.
This experiment tests a direct entropy representation, not a rule
that creates a number of identical notes. A block is eligible only
when it contains exactly two distinct complete section+note keys.
Each original record is consumed individually and in order when
training and making the source ID stream; the rANS encoder processes
each symbol once in reverse order. Both inverses emit exactly one
original record per symbol in forward order. No repeat instructions,
zero-width singleton model, procedural generation or multiplicity.
Other blocks retain existing production codecs. External record-list
eligibility is not established.

## Wire experiment

Outer frame <BI> contains generic byte codec and decoded body size.
The body starts with <BBIHH>: precision (12 or 16), context (0 or 1),
row count, frequency of symbol zero for previous symbol zero and one.
Context zero uses one frequency for both; context one uses the previous
decoded symbol and starts at context zero. Frequencies are rounded
empirical counts, clamped to 1..2^precision-1. Thus both symbols are
possible in every model. An unused context uses a balanced frequency.
Two distinct keys follow, each u32 length then exact u32 section plus
note bytes, in first-use order. The remaining stream is a u32
little-endian rANS state and byte-renormalization stream. Initial
encoder state L = 2^23; decoder must finish at L and consume every
byte. Canonical first-use order and model frequencies are checked.
Outer candidates: stored, DEFLATE, bzip2 and raw LZMA2, retaining only
shrinking nonstored layers. All encoded and decoded sizes bounded by
8 MiB and individual notes by 1 MiB. No recursive envelopes.

Two separately implemented state walks verify exact reconstructed
bytes. They share the generic byte codec library and framing limits;
full archive SHA-256 and ordered record identity remain required.

## Metrics and validation

The benchmark reports the actual rANS stream, the entire entropy
body (dictionary and model included), and stored frame cost **before**
generic byte compression; it reports whole-chart rates only if all
notes are covered by eligible blocks. Native Absolute is compared
with complete hypothetical revision-4/grouped-revision-4 byte counts,
including indexes and footer. All prior physical candidates remain
available; no new archive is published. Fixtures: skewed and uniform
binary, alternating binary, and one rare distinct record in a block.
The last is synthetic, not a general compression guarantee. Tests
exercise both precisions and contexts, exact ordered bytes, malformed
frames, singleton rejection and a sub-bit body. CI pending.

Cached fixed-width ID lookup from v0.84 remains a separate access
path. This sequential rANS stream cannot provide direct arbitrary
ordinal access without checkpoints or decoding a bounded page.
Future research must compare complete index costs and cold/cached
access latency before integrating an entropy page format. No engine
or production-format changes.
