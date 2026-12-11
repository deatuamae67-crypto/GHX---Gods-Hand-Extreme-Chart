# v0.102 — compact indexed rANS frequency metadata (tag 46)

Research tag 46 keeps the tag-45 stride, dictionary, continuous
entropy stream and adaptive checkpoint bytes unchanged. The only
change is the frequency table representation within the body.
The header remains the tag-41 <BBIH> model header inside the
tag-45 <II> stride/body-length frame. The frequency tables follow
the header in context order, with these six modes:

0. u8 mode followed by k-1 u16 frequencies; final frequency inferred.
1. u8 mode, u8 bit width, packed k-1 (frequency-1) residuals;
   final frequency inferred.
2. u8 mode, u16 count, sorted (u8 symbol, u16 positive residual)
   pairs for deviations from frequency one.
3. u8 mode alone, reuse exact preceding context table.
4. u8 mode alone, uniform normalization with the existing
   deterministic largest-remainder tie breaking.
5. u8 mode, u16 vocabulary size, sorted unique u16 frequencies,
   packed k vocabulary indices of width bit_length(size-1).

All fields little-endian. Packed fields have zero high padding.
Every decoded frequency is positive, below 2^precision, and the
sum is exactly 2^precision. Sparse indices are strictly ordered;
vocabulary indices must cover exactly the vocabulary. The
encoder compares complete table sizes and chooses the shortest,
with lexicographic byte tie breaking. Mode 0 alone always saves
one byte compared with a raw 2*k byte table. Uniform and identical
context models can take just one byte each. For four uniform
256-symbol models, table metadata is 4 bytes rather than 2048
bytes (99.8046875% reduction), excluding unchanged dictionary,
entropy stream, checkpoint table and framing. This is a theoretical
exact model-only case, not a measured complete archive.

The current Python prototype expands the bounded frequency
metadata into the tag-45 representation and reuses its verified
view. It also copies the compressed payload during transformation;
there is no new native or mapped reader yet. After verification,
lookup has the same stride bound and returns the same exact
records as tag 45. No note multiplicity, repeat opcode, or
procedural note generation. Model metadata reuse does not
replace any note. No production dispatch or GHXO integration.

Tests cover six modes, normalization for 3/17/256 keys, invalid
padding and indices, truncation, exact tag-45 payload reconstruction,
SHA-256 and random/boundary ordinals. Benchmarks compare complete
indexed block payloads, counting every model byte, at 20k/100k
notes across four existing fixtures. CI pending. No measured
compression gain or speedup claimed. Prior tag-45, native and
post-merge codec-40 gates were queued at inspection. No engine
changes.

## v0.103 — direct native and GHXO integration

The opt-in native IndexedEntropyView now parses all six tag-46
frequency modes directly from the bounded owned or mapped payload.
Only normalized frequency vectors and the bounded lookup tables
are reconstructed, not a tag-45 copy of the complete payload.
The record dictionary and rANS stream remain views of the original
compressed region. All metadata bounds and padding are checked;
full verification still recomputes model normalization, first-use
order, exact extent, every checkpoint and the raw SHA-256.

GHXO v2 now considers 46 alongside 43/44/45, selecting it only
when smaller than the corresponding tag-45 payload. The existing
original-payload fallback and force-indexed research option remain.
Native GHXO recognizes tag 46. No production codec registry change.
The Python reader still expands the compact frequency representation
into tag 45; no Python zero-copy claim.

New native tests exercise both owned and unaligned mapped paths
with 3/17/256 keys and explicitly force all six valid frequency
modes. The integrated fixture now requires tag 46 for eligible
multisymbol blocks. Updated CI gates are pending. Full verification
remains linear; native cache misses reverify the selected payload.
No measured new performance or compression gain, no stable release,
and no engine integration. All previously checked pending gates
were still queued at the beginning of this iteration.
