# v0.104 — compressed dictionary metadata (research tag 47)

Tag 47 transforms only the dictionary of tag 46. The normalized
models, first-use key order, entropy stream and checkpoints remain
exactly identical. Every original note still contributes its own
rANS transition. There are no repetition opcodes, multiplicities,
or generated note sequences.

The body retains the compact model header and tables. In place
of the k length-prefixed keys, it stores a little-endian <BII>
dictionary header: mode, uncompressed dictionary byte length,
stored length. The uncompressed dictionary is exactly k entries,
each u32 key length followed by the u32 section and exact JSON
note bytes, in original first-use order.

Modes:
- 0: exact original dictionary bytes.
- 1: front coding in first-use order. Each key has canonical
  unsigned LEB128 common-prefix length and suffix length, then
  the literal suffix. The first key uses the empty previous key.
  The prefix must be the longest shared prefix.
- 2: DEFLATE of the original dictionary bytes.
- 3: DEFLATE of the front-coded dictionary bytes.

The writer compares full representations including the 9-byte
header. Candidate selection requires a strict gain against both
the paired tag-45 and tag-46 payloads. The benchmark compares
the best complete payload at each fixed stride and retains tag
46 when smaller. No archive-size or performance gain is asserted
before benchmarks.

The inverse checks key length, exact count, uniqueness, prefix
and varint canonicality, all byte extents and full consumption.
Dictionary reconstruction is limited by the declared original
raw block budget (at most 8 MiB). DEFLATE uses bounded output and
rejects trailing or incomplete streams. The front-coded stream
has a conservative bound of raw dictionary bytes plus four bytes
per key, capped at 8 MiB. The reconstructed tag-46 payload must
also satisfy its original bounded frame grammar. Candidate
verification compares the exact parent payload and independent
raw record bytes, then checks the streaming raw SHA-256.

The Python view currently reconstructs bounded parent payloads
when opened, not a fully expanded sequence of notes. Queries
after verification reuse the same checkpoint and symbol-selection
algorithm. Dictionary reconstruction uses memory proportional
to the distinct key bytes, not the total number of notes.
Native direct parsing and GHXO integration are not implemented.
No production codec registration (31 development codec IDs).
No engine changes.

Tests cover every dictionary mode, common prefixes spanning
multiple varint bytes, malformed or duplicate keys, invalid
DEFLATE extent, exact parent reconstruction, wrong digest and
boundary/random lookup. Benchmarks use 20k/100k notes with ternary
skew, contextual 64-symbol, uniform 256-symbol and shared-prefix
256-symbol fixtures. All reported sizes include payload framing,
dictionary header, model and checkpoint bytes, not the complete
GHX archive. CI pending. Previously inspected native, post-merge
codec 40 and tag 45/46 runs were still queued.

## v0.105 — native dictionary decoding and GHXO integration

The opt-in native IndexedEntropyView now parses tag 47 directly,
using the existing compact frequency decoder. Mode 0 refers to
the stored dictionary bytes without copying. Modes 1..3 reconstruct
only the distinct dictionary keys into an owned bounded buffer.
The entropy stream and checkpoints stay in the original payload
mapping. DEFLATE expansion is bounded and rejects extra bytes,
truncation and oversized output. Front coding checks canonical
varints, longest prefix, exact raw extent and duplicate keys.
The dictionary is limited by the expected raw block extent,
with temporary front-coded inflation bounded by 8 MiB.
This is not a guarantee of zero memory use or zero decompression:
distinct dictionary entries must be available before querying.

GHXO v2 now considers 47 alongside 43/44/45/46; it requires a
strict payload gain over both paired 45 and 46 alternatives.
Native and Python research readers recognize tag 47. Original
payload fallback remains available. The Python prototype still
reconstructs bounded parent payloads. Existing production readers
do not dispatch tag 47; production registry stays at 31 IDs.

The native tests force all four dictionary modes and compare
exact random/boundary records in owned and unaligned mapped paths
with 3/17/256 keys; malformed dictionary modes, extent, varints
and DEFLATE are rejected. Integrated fixtures use a shared-prefix
17-key chart and require actual tag-47 blocks. The tests and
updated CI are pending; no new native result is certified.
The previously checked queued workflows remain a blocker.
Full verification is linear in raw record bytes, cold indexed
block cache misses verify the block again, and warm lookups keep
the existing stride bound. No engine modifications.
