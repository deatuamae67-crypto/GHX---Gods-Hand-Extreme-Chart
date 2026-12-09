# Experimental paged directory — revision 3

The original goal is the smallest practical lossless chart archive with one
individual note record per original note. No multiplicity, procedural note
generation, deduplication or rounding is allowed. Paging is optional and is
not necessarily a compression improvement. Existing GHX revisions 1/2
remain the stable interoperable formats.

Revision 3 is an experimental Python implementation, not a frozen wire
contract. Native readers/writers, temporal-query engine, transactional editor
and THR converter do not directly support revision 3 yet. Restore to
revision 1/2 for those tools. No engine integration or external record-list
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
validation of the entire archive. No trusted temporal pruning API exists
yet. Hierarchical temporal search and native parity remain outstanding.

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
