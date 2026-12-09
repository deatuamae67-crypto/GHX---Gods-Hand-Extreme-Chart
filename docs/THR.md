# THR interoperability profile (GHX v0.11)

This is a deliberately strict implementation of the numbered TBL v1 layout
observed in the Gods Hand engine's src/thr_chart.cpp and src/lzma_dec.hpp.
It is not a claim of compatibility with every historical Threadripper build.
See the upstream engine at https://github.com/deatuamae67-crypto/Gods-Hand-of-Principality-And-Demise/blob/main/src/thr_chart.cpp.

## Supported inputs

A ZIP/ZIP64 archive with one top-level *-metadata.json, tbl.format=1 and
minReader=1, and a selected zero-based part (default 0). Its prefix identifies
notes/ sections.bin, notes-00000.bin and succeeding tables. All note tables
must agree with the declared note count, file count, target records per file
and contiguous ordinal ranges. No unexpected note tables are accepted for that
prefix. No archive members are extracted to filesystem paths.

The 32-byte little-endian table header is 4 ASCII magic bytes, u16 version=1,
u16 record size, binary64 count and first ordinal, u32 flags and reserved
u32=0. TBLN has 16-byte binary64 timestamp, binary32 sustain, u16 raw lane,
u16 type index records. Type zero is null in the table and maps to the
three-field GHX note; positive type indexes map to nonempty strings. A
64-bit sustain override in TBLL (16-byte ordinal and length) is used when
present. TBLS holds 40-byte numbered section records with cumulative first
ordinal, split u64 note count, Psych field flags, beats and BPM. Filter bit 1
selects byte planes with modulo-2^64 deltas of the first eight bytes, reset
every 65536 records. TBLN bit 2 is accepted as an ordering hint, not a basis
for sorting. Each physical note record produces exactly one GHX record.

The converter supports methods 0, 8, 14 and 93. DEFLATE and LZMA output is
bounded to declared length + 1 and checked against ZIP CRC32. LZMA dictionary
limit is 128 MiB and liblzma context restrictions apply. Method 93 requires
the optional zstandard package and a single frame with known content size.
The ZIP entry count, entry sizes, section count, file count and note budget
are bounded. ZIP central directory parsing itself uses Python zipfile.
No extraction, shell execution, or procedural note creation occurs.

## Export and precision

GHX stores exact decimal numbers, while THR stores binary floating point.
Import uses Decimal.from_float (and preserves a negative zero spelling).
Export checks that every time and sustain is exactly representable as
binary64; a sustain not representable in binary32 gets a TBLL override.
There is no silent rounding. For example decimal 0.1 is not exactly
representable; the exact decimal value of a THR binary64 0.1 is accepted.
Supported GHX note arrays have three numeric fields (integer lane) and
optionally one nonempty string type. Lane is the original u16 value, not
remapped through gameplay lane/side logic. Explicit null and extra fields
are rejected rather than conflated. Nonfinite values are rejected.

Sections must have sectionNotes and may have mustHitSection, changeBPM,
altAnim, gfSection, sectionBeats and bpm. Other section metadata, additional
root metadata and missing sectionNotes are rejected on export. Song metadata
and events are copied as JSON values; keyCount is made explicit (default 4
if absent). THR import maps supported section presence bits to GHX properties.
Bundle conversion selects one part, not the complete bundle; it does not
preserve ZIP member ordering, names, arbitrary archive metadata, type-table
identity for duplicate type strings, or unknown extensions.

Unsupported Haxe extras.bin and legacy timed section layouts are rejected.
Their note-order and metadata semantics require further specification work.
The limits include 4,194,304 records per note table, 1,000,000 sections,
100,000 note files, 4,194,304 exact-length entries, 2^53 notes as a THR
numbering bound, GHX configurable manifest budget (default 64 MiB since v0.17) and a configurable default
10,000,000 note processing budget. Actual feasible sizes are lower.

## Validation and publication

Import independently validates the generated GHX and hashes the entire
decoded record sequence to compare with the intended input mapping. Export
reopens the THR, checks table framing, CRCs, counts, metadata and record
stream digest. Both write a temporary candidate and publish to a new path
using a same-filesystem hard link; existing destinations are not replaced.
Input must remain immutable. The largest THR member is read into memory;
conversion is bounded per member, not constant-memory at arbitrary scale.
GHX and THR archives remain unchanged on normal conversion failure.

## Benchmark

Run python thr_benchmark.py --notes 20000. The synthetic charts use explicitly
listed notes and binary-exact values, with identical song/section metadata.
The benchmark compares physical file bytes for GHX Absolute and THR store,
DEFLATE, LZMA and optional Zstandard (level 19). The timing scopes differ:
GHX packs a JSON input; THR exports an existing GHX and includes readback.
Sizes are directly comparable on these fixtures; times are not equivalent
codec-only measurements. No real-chart superiority, engine acceptance or
record-list approval is inferred.
