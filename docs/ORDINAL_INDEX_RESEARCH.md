# v0.93 — global ordinal index research (GHO1)

The existing paged/grouped and temporal directories locate physical
blocks or temporal candidates, not global note ordinals. GHO1 is an
optional research sidecar for existing paged revisions 3..8. It
does not alter the GHX archive, its codecs, note bytes, duplicates,
ordering or counts. It is not a production container revision or
an additional note codec.

## Wire layout

Header <4sIQQQ32s32s> (96 bytes): GHO1 magic, fixed-note stride
(256/1024/4096), actual note count, physical block count, source
file size, SHA-256 of exact source file bytes and SHA-256 of
ordered original records as independently validated. For every
nonempty fixed-note interval j, store <QQ> (16 bytes): physical
block ordinal containing note j*stride and first global note
ordinal of that block. Finish with SHA-256 of the entire table.
All integers little-endian. Exact file length is
128 + 16*ceil(actual_notes/stride). Empty archives have no entries.

The index is built by streaming block headers after independent
full archive validation. The table is streamed to disk with
constant auxiliary RAM; the existing reader and validator have
their own root/section metadata memory costs. An existing sidecar
destination may be atomically replaced, never the source GHX.

## Access and integrity

A verified reader computes the interval by integer division, reads
its 16-byte locator directly from disk, then scans at most stride
nonempty block headers. This bound holds even if each physical
block contains one note. Skipped compressed payloads are not read
or decompressed. The existing paged/grouped directory may decode
bounded directory pages/groups to find physical block offsets.

The target block alone is read and decoded, and its raw checksum
verified. Its explicit note offsets are cached in a bounded uint
array; subsequent lookups within that block use direct ordinal
arithmetic. No complete expanded chart file is created. Returning
a variable-size note remains output-sensitive. The lookup work is
bounded independently of total note/block count under fixed stride,
max block/page/group dimensions and machine-word/file-address model.
This is not a single I/O or instruction, and disk latency is not
guaranteed. First opening is linear in archive size/notes: full
independent validation, complete file fingerprint, exact table
comparison to verified source block counts and table hash. The
source and sidecar descriptors remain open and ordinary metadata
changes are detected; the files must be immutable during use.
No signature or concurrent-writer synchronization is provided.
A reader is not thread safe. No native/engine integration yet.

## Cost and scope

For 100k notes, the exact sidecar sizes are 6384, 1696 and 528 bytes
for strides 256, 1024 and 4096. These are formula-based costs, not
measured archive compression gains. They can exceed an entire
highly redundant GHX file; index compression is a necessary next
step, not a mandatory default overhead. The benchmark reports
actual GHX bytes plus all sidecar bytes, full verification time,
header traversal count, record retrieval and cached lookup times
for ordinary/grouped layouts and variable block targets. Tests
exercise revisions 3/4/8, empty archives, worst-case one-note
blocks, random/boundary ordinals, mismatched source, truncated and
resealed forged indexes. CI pending. No claim of production
certification or external record-list eligibility.

The earlier experimental entropy checkpoints (tags 42..44) remain
separate. This experiment uses existing production codec dispatch
for the target block, not direct indexed entropy lookup. Combining
global and local indexes and reducing index overhead are next gates.
At inspection all four pending promotion/index research workflows
were still queued. Main production codec count remains 30.
