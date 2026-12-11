# v0.106 — higher-order indexed entropy research (tag 48)

Tag 48 is an isolated research candidate, not a production or GHXO
registered codec. It retains one rANS transition per exact record.
No run counts, multiplicity instructions, procedural chart generation,
or removal of duplicate notes.

The model header <BBIH> contains precision, context order, record
count and dictionary size (3..256). The outer <II> header contains
checkpoint stride and exact body size. All integers little-endian.
Supported precision/order pairs are (12,2), (16,2), (12,3).
The rolling history is updated for every decoded symbol:
    history = ((history << 2) | (symbol & 3)) & ((1 << (2*order))-1)
Initial history is zero. This uses 16 or 64 contexts, not full
alphabet-to-the-power-of-order context tables. Dense slot tables
occupy at most 1 MiB, excluding other metadata and payload memory.
Models use the six tag-46 frequency representations, dictionary
uses the four tag-47 representations. The body then contains one
continuous rANS stream. Adaptive checkpoint columns store state,
byte offset minus four, and rolling history, with 4 or 6 context
bits before column compression. Fixed strides 256/1024/4096.

Full streaming verification recomputes model normalization,
canonical key order, raw size, all checkpoint states, terminal
state and SHA-256 without materializing the full record sequence.
A separate inverse uses cumulative binary search rather than
dense slot lookup and compares exact reconstructed records during
candidate validation. Fixed-stride lookup is bounded by the stride
after verification. This is a Python prototype; dictionary and
model metadata are reconstructed during opening.

## Local isolated algorithm checks

The rANS core (history, normalization, encoding and sequential
cumulative inverse) was exercised locally using copied algorithm
functions and synthetic four-symbol de Bruijn sequences of
100,000 symbols. Every decoded symbol, history and terminal state
matched. This was not an execution of the complete repository
module: network resolution prevented git checkout in the local
environment. The stream lengths including the four-byte state:

| Source order | Precision | Model order | Stream bytes |
|---|---:|---:|---:|
| 2 | 12 | 1 | 25004 |
| 2 | 16 | 1 | 25004 |
| 2 | 12 | 2 | 20 |
| 2 | 16 | 2 | 8 |
| 2 | 12 | 3 | 17 |
| 3 | 12 | 1 | 25004 |
| 3 | 16 | 1 | 25004 |
| 3 | 12 | 2 | 25003 |
| 3 | 16 | 2 | 25004 |
| 3 | 12 | 3 | 21 |

These are entropy streams only, not complete payload or archive
sizes. The deterministic sequences are synthetic benchmark inputs,
not compressed note-generation instructions. The best new local
stream result is 0.00064 bits/symbol; the prior measured binary
research stream of 0.00048 bits/note is still smaller numerically
on its different fixture.

The CI gate measures complete tag-48 payloads including all
metadata against the best tag-45/46/47 payload at the same stride.
Tests cover history, all model/stride configurations, exact
record reconstruction and selective random/boundary lookups,
malformed data and digest failures. Benchmarks use 20k/100k notes,
including random and skewed controls. No integrated compression
or speed claim before validation. Prior inspected CI remained
queued; no stable release, native tag-48 implementation or
engine changes.

## v0.107 — native rolling context and GHXO integration

The opt-in native IndexedEntropyView now accepts tag 48 in both
owned and mapped modes. The model header's order is checked before
conversion to 16 or 64 contexts. Only the original three supported
precision/order pairs are accepted. It uses compact frequency and
dictionary readers, bounded slot tables (at most 1 MiB), and the
existing adaptive checkpoint columns. The state history is
updated after each symbol; the symbol returned by the transition
is kept separately from that history, so a query returns the
exact dictionary key rather than confusing it with the context.

GHXO v2 now considers 48 with 43..47 and the original payload.
It compares complete per-block candidate payloads at the specified
local stride; this is not optimization over all full-file layouts.
The native and Python research readers dispatch tag 48. No ordinary
production codec registration or new stable archive version.

Conformance gates exercise all three model configurations and
all three strides for four synthetic distributions at 6000 and
100000 records. They compare owned and mapped exact record bytes,
reject invalid precision/order, malformed extents and bad digests,
and test physical GHXO archives containing actual higher-order
blocks. The selective Python query test disables full verification
and raw block decoding after verified open. Existing multialphabet
selection tests allow newer eligible tags instead of requiring a
superseded codec. CI is queued; these are tests added, not passes.
Local git checkout again failed DNS resolution, so no complete
native compile or execution is claimed for this iteration.

Full verification remains linear. Native cache misses reverify
the target block. Fixed-stride lookup after verification is bounded,
and dictionary reconstruction may consume memory proportional to
distinct key bytes. Files remain immutable. No God's Hand engine
or fork changes.
