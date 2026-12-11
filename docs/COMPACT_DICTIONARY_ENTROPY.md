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
