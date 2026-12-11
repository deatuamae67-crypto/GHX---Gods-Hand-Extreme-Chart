# v0.99 — native global ordinal research and codec 40 promotion

Codec 40 has been merged into the development main branch through
PR #2 (merge 006297bac51559897909fef7ec468f019de03721). The isolated
promotion gate 48876348101 passed Linux and Windows. Actual native
and Python archives both contained 20,000 notes, selected tag 40,
and occupied 602 bytes; exact ordered-record digest and resumed
pack verified. Linux differential security exercised 1,147 codec
cases with zero native or independent mismatches. Main now has 31
development production codec IDs; no public stable release or
external record-list eligibility claim. Post-merge CI remains
necessary. Historical compression profiles and existing wire
revisions remain unchanged; old readers cannot decode tag 40.

GHO2 gate 48872910899 passed. At 100k notes, revision 4,
target 65536, stride 256, actual GHO1 sidecar 6384 bytes,
GHO2 194 bytes on identical notes and 395 bytes on variable notes.
At stride 4096 the corresponding GHO1/GHO2 sizes were 528/164
and 528/219 bytes. These are index sizes, not entire archives.

## Native GHXO research

The optional C++17 OrdinalReader opens GHXO v1/v2 directly.
It validates the original prefix, bounded GHO2 page modes 0..4,
whole-index and source SHA-256, exact locator mapping against
physical block headers, and global ordered-record digest.
Revision 2 wrapper research prefix must be revision 4 with no
temporal index. V1 supports existing paged revisions 3..8.
It uses the existing native Reader for production blocks and
the mapped IndexedEntropyView for v2 tags 43/44. The latter
streams exact record bytes into SHA-256 and a validation visitor
without materializing an expanded raw block. This does not
constitute a separate independent full-archive implementation.

A new native Reader::block_header accessor obtains count and
physical payload location without reading the payload. The
ordinary frame-reading path calls this same header parser, then
reads the stored payload as before. After opening, the global
lookup uses a bounded locator page and scans at most the global
stride of block headers. On a new indexed target block it maps
the compressed region and verifies its raw SHA-256/checkpoints
again; subsequent access to that cached view uses at most the
local stride of rANS transitions. No whole raw block materialization
for indexed blocks. Ordinary fallback blocks still use native
visit_block and bounded raw decoding; the visitor scans that block.
File input must remain immutable. Size and mtime checks do not
provide protection against hostile concurrent writes. No concurrent
or reentrant callback guarantee. The note view lives only during
the callback. No guaranteed physical I/O latency.

The optional CMake target ghx-ordinal-research-test is tested against
actual Python-generated GHXO v1 paged/grouped and v2 binary/fallback
archives, random/boundary ordinals, exact note bytes, mismatched
budget, out-of-range queries, truncation, appended garbage and
resealed index mutations. Linux CI 6000/100000-note fixtures pending.
No native GHXO promotion yet. Mapping remains opt-in research.
No engine modifications.
