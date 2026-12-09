# Experimental paged directory — revision 3

The original goal is the smallest practical lossless chart archive with one
individual note record per original note. No multiplicity, procedural note
generation, deduplication or rounding is allowed. Paging is optional and is
not necessarily a compression improvement. Existing GHX revisions 1/2
remain the stable interoperable formats.

Revision 3 is experimental, not a frozen wire contract. Python writers and
Python/C++ readers support it, including native exact temporal queries.
Native writers support revision 3 in v0.19. The transactional editor and
THR converter do not yet directly write revision 3. Restore to revision
1/2 for those tools. No engine integration or external record-list
evaluation is performed before the standalone format is complete.

## Layout

- Header: GHX1 and little-endian u32 revision 3 (8 bytes).
- Existing consecutive BLK1 records and codecs 0–19, unchanged.
- Consecutive stored pages, containing only block directory entries and
  optional exact temporal bounds.
- Fixed directory entries, 56 bytes each: little-endian u64 page offset,
  u64 first block offset, u32 stored size, u32 decoded size, SHA-256 of
  stored page bytes (32 bytes).
- Root envelope: u8 mode (0 plain, 1 zlib), u64 expanded byte count,
  followed by root JSON bytes or a single zlib stream, respectively.
- Existing footer field layout, with magic GHP3, u64 root offset, u64
  stored envelope length, SHA-256 of complete root envelope.

The root JSON has exactly chart (original section skeleton), notes (u64
declared count), blocks (u64 block count), page_rows (1..4096), block_end
(u64 end of note block region), directory (u64 directory offset),
directory_sha256 (lowercase hexadecimal hash of all fixed entries), and
indexed (boolean). Page count is ceil(blocks/page_rows). All pages except
the last have page_rows entries. Empty archives have no pages or blocks.
Page extents are contiguous and terminate at the directory; the directory
ends at the root. Root stored and expanded sizes obey the configured
manifest resource budget, plus the 9-byte envelope for stored bytes.
Root compression is used only if smaller.

## Page encodings

Decoded pages are either JSON arrays of rows, or binary PGD1 pages.
JSON rows are [offset] without index, or [offset,[low,high,end]] with index.
All bound tokens are strings in the existing exact temporal decimal grammar.

PGD1 consists of four literal ASCII bytes PGD1, followed by one canonical
unsigned LEB128 positive offset gap for every row after the first. The
first offset is taken from the fixed directory entry. Reconstructed
offsets must fit u64. When indexed, three columns follow in low, high,
end order; each has exactly one length-prefixed ASCII decimal token per
row, with canonical uLEB128 lengths 1..1 MiB. No trailing bytes.
The binary encoding may omit a first offset because the directory already
stores it; it does not omit any individual note. All note blocks retain
their original framing and record counts.

Writers compare stored and zlib-compressed representations of JSON and
PGD1, selecting the smallest complete page payload. Raw and stored page
sizes must be 1..8 MiB, and stored <= raw. Equal sizes mean plain;
otherwise exactly one zlib stream is required. Hashes, lengths, first
offset, ordering, row count and exact page consumption are checked.
The converter rejects oversized pages; choose fewer entries.

## Access and validation

Opening authenticates the root and streams through the fixed directory
without storing all entries in memory. This is O(number of pages) I/O,
not constant-time opening. Page lookup uses direct fixed-entry seeking,
and caches 1..16 decoded pages (default two). The chart skeleton is still
fully materialized; the directory is paged, not the entire metadata tree.
The reader is not thread-safe. Source must remain immutable. Hashes detect
corruption, not a malicious author who can recompute hashes.

The independent validator does not import the reference paged reader.
It walks the complete physical block region and checks every individual
decoded record, section order, block hashes, actual counts, exact temporal
bounds, page and directory framing, and computes a SHA-256 of the entire
ordered raw record stream. Merely opening or visiting one page is not
validation of the entire archive. The native temporal engine supports verified opening (default) and explicit
trusted-index opening for revision 3. The latter is not full certification:
unvisited blocks and their bounds remain unverified. A visited indexed
block always has its actual temporal bounds independently recomputed.
Persistent hierarchical indexing remains outstanding.

## Commands

```sh
python ghx_paged.py pack chart.json chart-paged.ghx --profile absolute --page-rows 256
python ghx_paged.py convert chart.ghx chart-paged.ghx --page-rows 256
python ghx_paged.py verify chart-paged.ghx
python ghx_paged.py inspect chart-paged.ghx
python ghx_paged.py restore chart-paged.ghx chart-compatible.ghx
python paged_benchmark.py --notes 20000
```

Direct packing spools compressed pages and fixed entries to temporary disk,
never constructing a full in-memory flat directory or intermediate revision
2 archive. It verifies the complete ordered record digest independently
before no-overwrite publication. Temporary files consume disk space.
Conversion copies existing blocks unchanged; restore materializes the
legacy directory and obeys the legacy resource budget. Both validate before
publication. The chart skeleton and individual pages retain their existing
resource limits. There is no claim of petabyte-scale certification.

The current benchmark intentionally uses small 256-byte block targets to
exercise many directory pages; it is not an Absolute compression benchmark.
Always compare total archive bytes, with equivalent metadata and notes.


## Native paged reader and two-level query

The native Reader authenticates the root and streams through the fixed
directory at opening, then keeps one decoded page in its directory cache.
The public blocks(), indexed(), block_bounds(), directory_pages() and
directory_page_rows() methods work for revision 3 (page counts/width are
zero for earlier revisions). The legacy temporal_index() vector is only
populated for revision 2; use block_bounds() for either indexed revision.
manifest_json() returns the expanded root JSON in revision 3, not a flat
revision 1/2 manifest. A Reader is not thread-safe. Prefetch workers use
separate Reader instances, each with its own root and page cache.

The native TemporalReader verifies every record by default. Revision 3
does not allocate the old per-block flat temporal index. After validation,
it may derive one min-start/max-start/max-end summary per page, subject to
StreamingOptions::index_bytes. If the summary vector and retained decimal
strings do not fit, it discards all summaries and falls back to a
sequential page/block index scan; this does not change results. The
page_summaries statistic reports the number retained. These derived
summaries are not persisted, so the file size is unchanged. Query results
are streamed in original archive order. Both levels use exact decimal
comparison, including positive sustain overlap. The summary scan is
linear in the number of pages, not a persistent logarithmic search tree.

Trusted-index mode skips initial note validation and does not derive page
summaries. It may prune using unverified page bounds, so it is only
appropriate for immutable archives already independently validated.
Every visited indexed block still checks its hash, framing, individual
records, count and actual bounds. Unindexed archives fall back to verified
opening. A streaming callback may have received records before a later
error; consumers must discard output on failure.

```sh
ghx-native inspect chart-paged.ghx
ghx-native validate chart-paged.ghx --max-notes 10000000
ghx-native range chart-paged.ghx 1000 2000
ghx-native overlap chart-paged.ghx 1000 2000
```

The root chart skeleton is still materialized and the page cache is separate
from the note block cache and the optional summary budget. This is not a
total RSS limit. Native pack emits revision 3 when explicitly requested (v0.19).


## Native writer and layout search (v0.19)

```sh
ghx-native pack chart.json paged.ghx --profile absolute --indexed --page-rows 256
ghx-native pack chart.json best.ghx --profile absolute --indexed --optimize-layouts --optimize-blocks 262144 1048576
python ghx_paged.py optimize chart.json best-python.ghx --profile absolute --block-sizes 262144 1048576 --page-targets 0 64 256 1024
```

The native writer's page_rows option selects revision 3 if positive.
It uses temporary disk streams for pages and fixed entries, retaining
only the current page and bounded pending block compression jobs. It
compares the four permitted page candidates, writes the directory with
absolute offsets and computes its SHA-256 incrementally. The root is
always compressed if smaller, irrespective of the flat manifest option.
The 8 MiB page bound is enforced conservatively before retaining rows;
large bounds may require a smaller page width. Root metadata remains
in memory. The native writer preserves source numeric spellings and
JSON string spellings but strips irrelevant whitespace; its ordered
record digest is computed from these parsed records. Decoding must
match that digest before publication. Both writers use no-overwrite
publication for the layout search.

The layout search is finite and opt-in. The native CLI compares page
widths 0,64,256,1024, where 0 means the flat compressed-manifest writer
with plain fallback. Python accepts up to eight explicit widths and
both implementations accept at most sixteen block targets. Indexing,
note budget and compression profile remain constant across candidates.
Ties select smaller block size then smaller width (flat first). The
winner is selected by total file bytes, not block payload size alone.
The source fingerprint is checked throughout the search. Candidates
are re-encoded separately; no global optimum outside the tested space
is claimed. Resource or validation failures abort the operation rather
than silently skipping configurations. Native flat indexed validation
still has the older flat temporal index budget. For such huge inputs,
use direct paged packing instead of the mixed-layout search. The root
skeleton and section metadata are not paged yet.


## v0.25 — experimental compact physical blocks

Revision 4 retains the paged directory and full SHA-256 but replaces the
52-byte BLK1 header by a 35..40 byte header. The payload length follows
from block offsets. Python and native pack support --compact-blocks;
--optimize-headers compares complete paged layouts. Python reframe
converts between revisions 3/4 without recompressing notes. Defaults
remain unchanged. See [compact framing specification](COMPACT_BLOCKS.md).
