# Structural overhead research (v0.38)

The experimental cost study accepts fully verified revisions 4–7.
It preserves the entire note-block region, physical block headers,
stored payloads, raw SHA-256 checksums, and page payloads. It does NOT
truncate a digest, replace note integrity by a single file checksum,
or omit an individual note. Random digest bytes are not assumed
compressible.

## Model-bank representations

The existing five 256-entry positive frequency arrays (sum 4096 each)
are compared with four hypothetical base64-wrapped representations:
little-endian u16, packed 12-bit frequency-minus-one, sparse deviations
from 1, and deviations from the modal frequency (ties smaller value).
Sparse/modal use canonical uLEB128 exception count, positive index
gaps from -1, and zigzag frequency differences; modal also stores the
base frequency. Reject invalid count, gaps, range, totals, noncanonical
base64, trailing data and redundant exceptions. Decode must equal the
original five arrays. Count the final compressed root envelope rather
than just the raw bank bytes. The base64 wrapper makes root JSON
serialization unambiguous. These are hypothetical representations;
existing readers still require the JSON arrays.

## Grouped block page directory

Existing directory entries are 56 bytes each: page position, first
block position, stored/raw sizes and full SHA-256. Test groups of
16, 64 or 256 consecutive entries. The table precedes the group
payloads, and consists of 48-byte little-endian records
(relative region offset u64, stored/raw u32, SHA-256 of stored group).
The root directory digest authenticates this table, and an extra
directory_groups key identifies group width. Group count follows from
existing page count. Each group uses a canonical uLEB128 absolute first
page position, then one entry per page: positive first-block offset
delta (from zero at group start), stored size, raw-minus-stored size,
and all 32 digest bytes. Later page positions are inferred from
preceding lengths. Optional zlib if smaller, as with existing pages.
Groups are verified against the complete original directory entries,
including every digest. A future random access reader would need
one additional group lookup and decode; the table and group cost is
included. No production reader or wire revision is assigned.

The cost combines the unchanged prefix through the block page data,
the candidate directory, unchanged section page bytes with relocated
section directory, final compressed root and 52-byte footer. The
canonical unchanged-layout candidate is a control; actual input
size remains eligible. Root hashes and group hashes are charged at
full length. Source SHA-256 is checked before/after; independent
source validation verifies all records. The counting sink does not
publish an experimental archive. Residual and predictor representation
changes are separately evaluated in the predictor research.

    python overhead_research.py chart.ghx
    python overhead_benchmark.py --notes 16000 --block-target 256 --page-rows 2

The benchmark deliberately stresses small block/page overhead and
also compares larger blocks. It does not imply these targets are
optimal for the original chart. No weakening of integrity or new
production wire format is justified solely by synthetic savings.
