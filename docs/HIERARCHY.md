# Experimental GHXI v1 persistent temporal hierarchy (GHX v0.33)

GHXI is an optional auxiliary file, not a new GHX wire revision. It never
contains substitute notes, note generators or multiplicity declarations.
Existing GHX files and compression-size comparisons remain unchanged; report
the auxiliary file size separately, or sum both for indexed-storage comparisons.
Supports indexed paged GHX revisions 3–7.

    ghx-native build-hierarchy chart.ghx chart.ghxi
    ghx-native verify-hierarchy chart.ghx chart.ghxi
    ghx-native hierarchy-range chart.ghx chart.ghxi 1000 2000 --trusted-index --stats
    ghx-native hierarchy-overlap chart.ghx chart.ghxi 1000 2000 --trusted-index

The build validates all original records and embedded bounds, computes the
archive SHA-256, writes a temporary tree, independently revalidates the
tree against the source, and publishes without overwriting. The archive
must remain immutable. Full verification checks all source records, all
nodes, all page summaries, tree extents and source SHA-256.

## Binary layout

All integers are unsigned little-endian. Header: 4 bytes GHXI, u32 1.
Nodes are postorder, with leaves corresponding to consecutive block
directory pages. A subtree with page interval [lo, hi) is split at
lo+floor((hi-lo)/2); the leaf interval contains exactly one page.

Each node contains three successive u32 byte lengths and their respective
exact decimal ASCII tokens (minimum start, maximum start, maximum sustain
endpoint). Each length is 1..1048576. A nonleaf then contains two 44-byte
references in left/right order: u64 absolute offset, u32 node byte length,
32-byte SHA-256 of the referenced node bytes. Leaf nodes have no references.
Node sizes are at most 8 MiB. The internal bounds are componentwise min,
max, max over child bounds. The two child subtrees and parent are physically
contiguous in that order. The entire tree occupies the bytes between header
and footer, without gaps. The root is the last node.

156-byte footer: GHIE (4), archive byte length (u64), exact archive footer
(52 bytes), archive SHA-256 (32 bytes), number of block directory pages
(u64), block page width (u64), root reference (44 bytes). Empty trees have
zero offset and length and 32 zero hash bytes. No nodes are written.

## Trust and complexity

The fast query is explicitly opt-in. It requires a previously verified,
immutable pair of local files. It compares the archive byte length and
footer, validates the root manifest, checks every visited hierarchy node
hash and validates accessed archive page/block payloads. It does NOT hash
the entire archive or directory on each opening, or prove that unvisited
nodes have true bounds. SHA-256 hashes do not provide authenticity against
an attacker who can rewrite a file and its hashes. Do not use the fast
path with untrusted or modified files. Reverify after moving to an
untrusted filesystem or changing either file. Output is streaming; discard
it on error.

Tree construction and validation use O(log P) recursive depth and bounded
page/record buffers, where P is the page count. Query traversal visits
matching subtrees in archive order, so duplicate notes and unordered times
are preserved. Sparse, time-local data can benefit substantially; heavily
overlapping intervals can force a linear scan. No universal logarithmic
query bound or whole-process memory bound is claimed. The root chart is
still materialized; revision 6/7 minimizes section metadata in that root.
The sidecar is optional and has a size cost; it is not included in the
default minimum-size chart. Native build/query/verify are provided; Python
independently parses the wire format in conformance tests, not yet as a
production query CLI.

## GHXH v1 integrated single-file envelope (v0.34)

GHXH is an optional outer envelope, not an eighth note-container revision.
The ordinary indexed GHX revision 3–7 is stored as an exact byte prefix;
the GHXI v1 bytes follow unchanged, then a 24-byte little-endian trailer:
`GHXH` (4 bytes), u32 version 1, u64 base GHX length, u64 GHXI length.
The two lengths plus 24 must equal the physical file size. All GHXI node
offsets are relative to the GHXI region, and its binding SHA-256 covers
only the GHX prefix. Existing root/footer/directory hashes are unchanged.
The envelope is deliberately opened using explicit commands, not silently
accepted by legacy readers or mutating tools. Extraction returns the exact
original GHX bytes. Nested envelopes are refused. No temporary extraction
is required for selective queries or verification.

    ghx-native embed-hierarchy chart.ghx integrated.ghx
    ghx-native verify-embedded integrated.ghx
    ghx-native embedded-range integrated.ghx 1000 2000 --trusted-index --stats
    ghx-native embedded-overlap integrated.ghx 1000 2000 --trusted-index
    ghx-native extract-hierarchy integrated.ghx original.ghx

Python provides equivalent operations and a production GHXI reader:

    python ghx_hierarchy.py build chart.ghx chart.ghxi
    python ghx_hierarchy.py verify chart.ghx chart.ghxi
    python ghx_hierarchy.py range chart.ghx chart.ghxi 1000 2000 --trusted-index
    python ghx_hierarchy.py embed chart.ghx integrated.ghx
    python ghx_hierarchy.py verify-embedded integrated.ghx
    python ghx_hierarchy.py embedded-range integrated.ghx 1000 2000 --trusted-index --stats
    python ghx_hierarchy.py extract integrated.ghx original.ghx

Python and C++ can read one another's sidecar and envelope. Equivalent
exact decimal bound spellings need not have identical bytes. Query output
is the original binary record framing and original JSON bytes, not a
re-serialization. Fast query requires a previously verified immutable
file or pair, and skips global directory scans. Full verification scans
all notes and tree nodes; checksums are not signatures. The additional
storage cost is GHXI length + 24; for maximum compression do not embed.
