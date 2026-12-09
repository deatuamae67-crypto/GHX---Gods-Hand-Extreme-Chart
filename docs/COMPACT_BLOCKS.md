# Experimental revision 4 — compact physical block framing (v0.25)

This optional paged container revision changes block framing, not the
individual note representation or the set of 25 existing codecs.
Revision 3 remains available, and revisions 1/2 remain unchanged.

## Wire layout

The eight-byte file header is GHX1 followed by little-endian u32 4.
The page encodings, fixed page directory, root schema, root compression
envelope and 52-byte footer layout are identical to revision 3, except
the footer magic is GHP4. The root and directory hashes are unchanged.

Each block at the authenticated directory offset consists of:
- one unsigned byte codec ID;
- canonical unsigned LEB128 actual record count (positive);
- canonical unsigned LEB128 raw decoded size (positive, at most 8 MiB);
- all 32 bytes of SHA-256 of the decoded raw record stream;
- compressed payload, ending at the next block offset, or block_end
  for the last block.

The payload length is inferred from that extent after the variable
header. It must be positive and at most 8 MiB. Count must not exceed
raw size divided by eight. Each integer consumes at most four bytes,
with no redundant terminal zero group. Unknown codec IDs are rejected.
Every record is decoded and validated under the existing rules;
declared count must equal the actual individual record count, and
all raw bytes and the complete payload must be consumed. Indexed
archives additionally verify exact temporal bounds. No count multiplier,
record generator or deduplication is introduced.

The former BLK1 header is 52 bytes; this header uses 33 bytes plus the
two varint lengths, i.e. 35..40 bytes under the current raw block bound.
Savings are 12..17 bytes per block for identical payloads. Complete file
savings depend additionally on compression of the recalculated offsets
and root metadata. The integrity check is still full SHA-256, not a
shorter checksum. Hashes detect corruption, not malicious authors who
can replace the data and recompute hashes. Revision 4 requires the
paged directory for decoding block lengths; independent recovery by
scanning BLK1 magic is no longer available.

## Usage

    python ghx_paged.py pack chart.json chart.ghx --compact-blocks
    python ghx_paged.py reframe revision3.ghx revision4.ghx
    python ghx_paged.py reframe revision4.ghx revision3.ghx --legacy-blocks
    python ghx_paged.py restore revision4.ghx flat.ghx
    python ghx_paged.py verify revision4.ghx
    python ghx_paged.py optimize chart.json best.ghx --optimize-headers
    ghx-native pack chart.json chart.ghx --profile absolute --indexed --page-rows 256 --compact-blocks
    ghx-native pack chart.json best.ghx --profile absolute --indexed --optimize-layouts --optimize-headers
    ghx-native validate chart.ghx

The Python reframe operation copies each stored block payload, codec,
count, raw size and digest unchanged and recalculates only framing,
offsets, directory and root. Independent validation compares the ordered
record digest before publication. Source must remain immutable.
Restoring to revision 1/2 reconstructs BLK1 framing and materializes
the flat directory; legacy metadata budgets still apply.

Python --optimize-headers compares revisions 3 and 4 for each nonzero
page target by reframing the already encoded candidate. Native
--optimize-headers compares both by separate complete pack operations.
With --optimize-layouts, flat candidates remain eligible; with explicit
page rows only the two paged revisions compete. The previous default
behavior is unchanged. The native compact-only flag requires explicit
page rows. Existing Python adaptive segmentation still uses the
conservative old 52-byte local cost heuristic; native uses actual
candidate header bytes. Whole-file comparisons use actual file sizes.
All 25 prior codecs are unchanged. Existing revision 3 readers cannot
read revision 4. Native editor, THR conversion and generic flat-only
tools require restoration before use. The root chart skeleton remains
materialized; persistent hierarchy and section paging remain open.
This is experimental, not a frozen standalone release.

## Validation

    python -m unittest discover -s tests -p test_compact_blocks.py -v
    python compact_blocks_benchmark.py --notes 20000

Benchmarks compare identical payloads and metadata with different block
targets, including full on-disk overhead. The smaller block targets
intentionally stress directory/header overhead, not the optimum block
size for a chart. No engine integration or external list review.
