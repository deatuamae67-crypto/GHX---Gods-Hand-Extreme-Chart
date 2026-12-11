# v0.101 — native indexed multisymbol entropy and GHXO integration

The opt-in C++ IndexedEntropyView now recognizes research tag 45
alongside tags 43/44. It reads the exact tag-41 model/dictionary
body and adaptive checkpoint columns, with 3..256 distinct keys,
one or four context models, and 12/16-bit frequency precision.
Dense tables select a symbol directly. The full verification
recomputes the largest-remainder normalization with stable
symbol-index tie breaking, verifies first-use ordering, exact
record lengths, terminal state, every checkpoint and SHA-256.
The existing binary grammar and model normalization are retained.
Both owned and bounded mapped payload constructors are supported.
No expanded record array is allocated for indexed verification
or lookup. The maximum dense-table storage is 256 KiB, excluding
dictionary views, other metadata and mapping/page-cache resources.

The GHXO v2 experimental builder considers tag 45 at the selected
local stride, alongside 43/44, with the original payload fallback.
Python and native GHXO readers now dispatch tag 45. The ordinary
archive codec registry remains unchanged (31 development IDs).
The new native reader does not automatically make older readers
compatible with tag 45; no production wire revision or stable
release is declared. Source record order and duplicate notes
remain exact, with one entropy coding transition per record.

Cross-language tests cover 3, 17 and 256 keys at every supported
precision/context/stride, owned and unaligned mapped payloads,
invalid digests, malformed extents and exact record bytes.
Integrated tests cover physical ternary GHXO v2 charts with
mapped native access, a 17-key Python fixture with full raw
decoding disabled during queries, binary and fallback cases.
CI pending; no new native speed or compression result is claimed.

Prior GHXO v2 binary research gate 48882318117 passed. At 100k
notes, local stride 4096, complete files were 653 B (rare),
663 B (alternating), 1721 B (skewed), 13180 B (uniform). These
are real physical files including GHO2, not optimized comparisons
against every Absolute profile candidate. Best 0.05224 bits/note
with both indexes. Codec-40 post-merge and prior native gates
were queued at inspection. Initial verification is linear;
native target-block cache misses reverify the selected payload.
Files must remain immutable. No God's Hand engine changes.
