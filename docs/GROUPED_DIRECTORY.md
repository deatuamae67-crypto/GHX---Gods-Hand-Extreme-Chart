# Revision 8 — grouped page directories (v0.40)

Revision 8 has header GHX1 + little-endian uint32 8 and footer GHP8.
The root is the original revision 4/5/6/7 schema plus exactly two
keys: base_revision (4,5,6,7), directory_groups (16,64,256).
The base determines the model-bank and section metadata semantics.
No change to the raw record stream, note codecs or block/page framing.
Revisions 1–7 remain readable and writable. Older readers reject 8.

The original 56-byte fixed page directory is replaced by a table of
48-byte entries (relative group position u64, stored/raw u32, full
SHA-256 of stored group), followed by contiguous group payloads.
Group count is ceil(page_count / directory_groups). Table bytes are
hashed by root directory_sha256. First group position is 48*group_count;
all group extents are contiguous through section_start or root start.
Empty directory: zero bytes and SHA-256 of empty input.

Each group contains canonical uLEB128 first page payload offset, then
one record for each consecutive page: positive first-block offset delta
(initial previous first-block offset zero), positive stored length,
raw-minus-stored length, and 32-byte original page SHA-256. Subsequent
page payload positions follow from previous stored lengths. Optional
DEFLATE if strictly smaller; equality means stored. Bounds are the
existing 8 MiB per expanded group/page and 256 entries per group.
All decoded integers fit uint64; exact consumption, group/page hashes,
cross-group extent continuity and block order are checked. No hash is
shortened. Full validation verifies all source/result record bytes.

Conversion preserves the prefix from byte 8 through the block page
payloads byte for byte, and relocates section directory offsets without
re-encoding stored section pages. Python and native implementations
compare actual complete files, keep original on size ties unless forced,
and publish only validated candidates to a new destination. Width 0
restores the original base revision without recompressing note blocks.

    python ghx_grouped.py source.ghx target.ghx --widths 16 64 256
    ghx-native reframe-groups source.ghx target.ghx --widths 16 64 256
    ghx-native reframe-groups grouped.ghx base.ghx --widths 0 --force
    ghx-native validate grouped.ghx
    ghx-native block grouped.ghx 0

Global optimization additionally compares all requested grouped widths
for every eligible base revision, not just the previously selected
winner. Opt-in only; defaults remain unchanged.

    python ghx_paged.py optimize chart.json best.ghx --group-targets 16 64 256
    ghx-native pack chart.json best.ghx --profile absolute --indexed --optimize-layouts --group-targets 16 64 256 --train-models

Random access uses a bounded group cache, followed by ordinary page
lookup. Normal opening validates the complete table and page-entry
stream; explicitly trusted directory opening skips the global scan
under the existing immutable previously validated archive contract.
Full SHA-256 integrity is not a digital signature.

The existing native selective editor and archive-trained compressor
require conversion to base revision before editing or retraining.
The grouped conversion does not automatically regenerate optional GHXI
or GHXH hierarchy data; regenerate after conversion. No in-place edits.
Real-corpus and extreme-scale validation remain required.
