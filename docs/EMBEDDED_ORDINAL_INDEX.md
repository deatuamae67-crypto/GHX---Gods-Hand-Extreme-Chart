# v0.95 — GHXO embedded ordinal index research

GHXO v1 is an experimental wrapper, not a new GHX revision.
Its layout is the exact original GHX paged archive (revisions 3..8),
the exact GHO2 sidecar, and a 24-byte little-endian trailer
<4sIQQ>: GHXO magic, version 1, original archive byte length,
sidecar byte length. No existing note or metadata bytes are
rewritten. The total physical size is archive + GHO2 + 24 bytes.

The reader opens the archive with a logical prefix extent, and a
separate bounded relative-offset descriptor for the embedded index.
It independently verifies the archive prefix and ordered record
digest, validates the sidecar digest and every locator against
source headers, and checks file identity before and after opening.
It then inherits GHO2's bounded global ordinal lookup and target
block cache. No temporary extraction or full expanded chart file
is required for queries. Full verification on opening is linear,
and the target block is still decoded on a cache miss. The
experimental local rANS checkpoint codecs 42..44 are not yet
connected to this reader. The files must remain immutable.
Existing production readers need wrapper support before they can
open GHXO directly.

Embedding uses a temporary candidate and an exact byte copy, then
validates before publishing to a new destination. Extraction
verifies the wrapper, restores the exact original archive bytes
and independently validates them before publication. Existing
destinations are rejected. The source remains untouched.
Tests cover paged/grouped archives, empty input, exact extraction,
ordinal parity and corrupt/resealed indexes and trailer extents.
The benchmark reports actual combined bytes including the
24-byte trailer, verified opening and in-place lookup time on
20k/100k notes. CI pending. No new production codec or engine
integration; GHO2-only wrapper, no automatic GHO1 fallback.

## Prior gates at inspection

Tags 42 and 43 passed. For 100k notes at stride 4096, the verified
tag-43 payloads are 1206 B (skewed), 12686 B (uniform), 153 B
(rare), 156 B (alternating), versus 1296/12767/270/270 B for tag
42. These are bounded research block payloads, not entire archives.
The codec-40 promotion gate failed on both Linux and Windows at
an archive fixture alternating section 0 and section 2, violating
the existing nondecreasing section-order invariant. The fixture
was corrected to use one section on the promotion branch. Rerun
pending; main remains unchanged regarding codec 40. Tags 44
and GHO1/GHO2 gates were queued at inspection.
