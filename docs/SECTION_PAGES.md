# Experimental revision 6 — section metadata paging (v0.29)

This revision is for metadata scalability, not the rejected multi-bank
regional compression proposal. It uses compact revision 4 note blocks
and exactly the existing codecs 0..26. Codec 27 and trained banks are
not supported in revision 6. The revision is opt-in. Native reading and writing are supported. No earlier wire grammar changes.

## Physical order

GHX1 + little-endian u32 6; compact note blocks; block-index pages;
fixed block directory; section metadata pages; fixed section directory;
root envelope; existing 52-byte footer with magic GHP6.

The original root schema is extended by exactly five keys:
- section_count: integer in 0..2^32 (number of individual sections).
- section_rows: integer in 1..4096 (sections per page except last).
- section_start: byte offset immediately following the block directory.
- section_directory: byte offset immediately following section pages.
- section_directory_sha256: lowercase SHA-256 hex of the directory.

The original chart key contains the exact root/song metadata, but
song.notes is an empty array in the root. All section objects (including
empty sections and sections with absent sectionNotes) are stored in
their original order in the pages. A present sectionNotes field must
be an empty array. No individual note is stored in these pages.

Each page is one UTF-8 JSON array of section skeletons. Raw size is
1..8 MiB; use one zlib stream only when strictly smaller than plain.
A directory entry is 48 bytes, struct <QII32s: absolute page offset,
stored length, raw length, SHA-256 of stored page bytes. The fixed
directory ends exactly at the root. Pages are contiguous; each except
the final page has section_rows entries. An empty section array has
zero pages. The root SHA-256 covers both directory digest strings.
Block directory extent ends at section_start; all prior block and
temporal integrity rules remain unchanged.

## Streaming API

    python ghx_paged.py pack chart.json chart.ghx --profile fast --section-rows 128
    python ghx_paged.py inspect chart.ghx
    python ghx_paged.py verify chart.ghx

Direct pack calls a section callback as soon as its skeleton is
parsed, rather than appending it to a full list. Current section
page bytes and note block bytes are bounded; temporary page/entry
streams are spooled to disk. A single section and non-section
metadata are still materialized. An oversized section page is
rejected; choose fewer rows. This is not a constant total memory
guarantee for arbitrary metadata or compression profiles.

PagedReader.sections is an integer-indexed lazy Sequence. Its cache
has the same configurable 1..16 page count as the independent block
page cache. PagedReader.root_chart exposes the small root skeleton;
explicit PagedReader.chart access materializes all sections for
compatibility with callers expecting a normal JSON dictionary.
Do not use chart for bounded-memory reading. Opening authenticates
both fixed directories, not every page or note. Full independent
validation scans all section pages, including unused sections, then
validates each record against the relevant section. It returns a
SHA-256 of length-prefixed raw section pages in addition to the
ordered raw-record digest. Direct packing checks both digests before
publication.

Restore materializes full old metadata and therefore still requires
the flat manifest budget. Reframe rejects revision 6 rather than
dropping section pages. Training and corpus auditing do not yet accept revision 6; use restore where feasible. There is
no persistent temporal hierarchy yet. The page cache limits raw
page size but Python object overhead is not included in that bound.

## Validation

    python -m unittest discover -s tests -p test_section_pages.py -v
    python section_scale.py --sections 100000 --section-rows 128

Compare isolated pack/read worker wall time and process peak RSS on
Linux (unavailable on Windows through resource), full file sizes,
exact section metadata digests and raw-record digests. The flat and
paged representations have identical notes and metadata; independent
page framing can increase file size. This is a scalability choice,
not a promise of stronger compression. No engine integration or
external record-list eligibility review.

## Native reader (v0.29.1)

The native Reader authenticates both directories while opening the root,
loads one section page on demand, and validates every section page in
visit_all(), including unused sections. The section page cache is separate
from the block page cache. Reader::sections(), section_pages(),
section_page_rows(), section_has_notes(index) and section_page_json(page)
expose the paged structure. The last returns the exact decoded JSON array
of a page, not a fully materialized chart. manifest_json() returns the
small root, with an empty song.notes array. API callers must not mistake
that empty root array for the total section count. Section queries and
trusted temporal queries check accessed pages; only full validation
checks all pages and records. As before, source files must be immutable
while open and Reader instances are not thread-safe.

    ghx-native inspect chart.ghx
    ghx-native section-page chart.ghx 0
    ghx-native validate chart.ghx

Linux section_scale.py now reads VmHWM from /proc/self/status, avoiding
ru_maxrss values inherited from the launching process before exec.
Combined trained-bank/section paging remains separate work. No change to the revision 6 wire grammar.

## Native writer (v0.29.2)

    ghx-native pack chart.json chart.ghx --profile absolute --section-rows 128 --indexed --workers 4
    ghx-native pack chart.json best.ghx --section-rows 128 --optimize-blocks 262144 1048576 8388608

The section-rows option selects revision 6 and implies compact blocks;
block page rows default to 256 if not provided. Block-size and segmentation
search remain available for this explicit layout. Automatic layout/header
search is rejected with section-rows because those searches include flat or
noncompact candidates. The library WriterOptions requires explicit positive
page_rows and compact_blocks=true when section_rows is nonzero.

The importer writes each section skeleton after its individual notes,
maintaining only the current section and current metadata page. Native
Writer::append_section accepts ordered section ordinals starting at zero.
Section pages and their fixed directory are spooled to temporary disk files;
root framing is unchanged from the Python implementation. The importer
hashes the exact serialized section page sequence independently of the
writer and compares it with the decoded output, along with the ordered raw
note digest, before atomic no-overwrite publication. All section pages are
validated, including unused sections. The exact native section JSON lexical
representation may differ from Python serialization while preserving JSON
values. The direct Writer API, as before, requires caller-managed validation
and rollback. No trained models are added to revision 6 in this change.

Native scale regression:

    python native_section_scale.py --native build/native/ghx-native --sections 100000

The harness compares complete native revision 4 and 6 outputs and
checks canonical section metadata and ordered record digests. Native
child peak RSS is measured with GNU time where available (Linux), not
the Python harness. It is not a formal process-wide memory bound.


## v0.30 — combined section paging and trained models

Experimental revision 7 combines the existing section pages and shared
trained model bank. Python train_models.py accepts revision 6 sources
and selects by complete file size. Native reading and Python global
section/training search are supported. Native training remains pending.
See [COMBINED.md](COMBINED.md). No new codec or change to earlier revisions.
