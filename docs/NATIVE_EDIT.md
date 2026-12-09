# Native selective editor (v0.35)

    ghx-native edit source.ghx target.ghx plan.json --profile absolute --block-size 1048576

All seven ordinary revisions are supported. The JSON plan uses the same
original zero-based ordinal semantics as the Python flat editor:

    {"operations":[
      {"op":"insert","index":10,"section":0,"note":[100,2,0]},
      {"op":"replace","index":12,"section":0,"note":[120,1,0]},
      {"op":"delete","index":15}
    ]}

Operations refer to original records, not an array whose indices shift.
Insertions occur before the specified ordinal, in plan order. Index equal
to source count appends. A delete or replace may target an ordinal only
once. Duplicates remain distinct ordinal records. Only existing sections
with a sectionNotes array may receive records. The result must preserve
nondecreasing section order; no timestamp sorting is performed. New note
tokens preserve numeric spelling, string escapes and object order; only
whitespace outside strings is removed. Plan limit 8 MiB / 100000 operations;
note and raw block format limits remain unchanged.

Every source block is decoded and validated; untouched compressed blocks
are copied byte for byte, and only modified blocks and appended records
are recompressed. Insertion at a block boundary belongs to the following
block. A modified block may split or disappear. The editor rebuilds
directory offsets and exact temporal bounds, retains original revision,
page widths, root chart JSON, compressed section pages and trained model
bank. Flat revision 1/2 optionally compresses its manifest. For revisions
5/7 the original model bank remains valid but is not retrained; changed
blocks can use codec 27 if it is smaller.

Before no-overwrite publication, the output is decoded and its ordered raw
record SHA-256 compared with the intended edited stream, all metadata and
section pages are checked, and the source fingerprint is rechecked.
A source or output integrity error aborts the operation. Source must remain
immutable. Report fields: actual_notes, source_notes, copied_blocks,
rewritten_source_blocks, new_blocks, record_sha256, valid.

This is selective recompression, not sublinear authenticated editing or
in-place mutation. Full validation scans every source/output record.
A separate output and temporary disk space are required. No index
sidecar or GHXH envelope survives an edit: extract an ordinary GHX first,
edit it, then regenerate the optional hierarchy for the new archive.
Python's existing flat editor is unchanged; native conformance tests
independently validate all seven revisions using Python validators.
