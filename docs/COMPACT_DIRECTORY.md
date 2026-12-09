# Codec 24 — compact binary directory (v0.24)

This is a lossless structural improvement to codecs 16, 17, 18, 20, 22
and 23. No new numerical predictor, entropy model or note-level shortcut
is introduced. Every existing column stream may be copied byte-for-byte.
The GHX header, BLK1 framing, SHA-256 integrity, note counts, chart metadata,
and supported container revisions are unchanged.

## Directory grammar

The payload begins with a canonical unsigned LEB128 row count, as before.
Exactly five column descriptors follow, in section/time/lane/sustain/suffix
order. Each descriptor begins with a single unsigned byte:

- bits 0..4: local subcodec ID (0,1,2,3,7,9,12,13,20,21);
- bits 5..6: numeric mode (0..3, only mode 0 for section and suffix);
- bit 7: equal-length flag, set exactly when stored length equals expanded
  stream length (before reversing the numeric transform).

For the first four descriptors, write canonical uLEB128 stored length
immediately after the descriptor byte. For the fifth descriptor, omit
this field: its stored length is the number of bytes remaining after
the full directory, minus the sum of the first four stored lengths.
For each descriptor, including the fifth, write canonical uLEB128
expanded length only if bit 7 is clear. If bit 7 is set, expanded
length equals stored length. After the five descriptors, concatenate
the five stored streams in the usual order.

All five lengths satisfy 0 < stored <= expanded <= 8 MiB. Subcodec 0
requires equal lengths. The decoder rejects a redundant explicit
expanded length equal to stored length; unknown subcodec IDs; invalid
column/mode combinations; noncanonical varints; missing bytes; and
invalid final extent. Ordinary byte/column decoder checks and exact
record reconstruction still apply. The expanded transformed column
aggregate remains bounded to 8 MiB. The outer raw-record SHA-256 must
still be checked by the archive reader.

All numeric mode grammars, including codec 23 patched residual methods,
and local subcodec grammars, including context and raw LZMA2, are exactly
those of codec 23. A decoder must not interpret codec 24 as a nested
local subcodec. Earlier binary directory codecs keep their original
syntax.

## Exact header savings

Relative to the same five stored streams in the old binary directory:

- five bytes saved by merging mode and codec identifiers;
- the canonical uLEB128 stored length of the last stream is omitted;
- the canonical uLEB128 expanded lengths of equal-length streams are
  omitted.

At least six bytes are saved per reframed directory, with larger
savings when lengths need multiple bytes or several streams are stored
without an outer compressor. This is an exact structural bound, not a
guarantee that every chart becomes smaller: other block codecs may
already outperform the compact directory.

## Search and compatibility

Absolute retains the v0.23 candidate set. Each of the six binary
directory candidate families is also tried in compact framing. Reframing
does not rerun its numerical or byte compressor. Codec 24 competes
against the previous complete payloads and is selected only when
smaller and exact byte reconstruction succeeds. At identical block
boundaries, the stored payload cannot increase relative to v23-absolute.
The archive-wide layout/segmentation optimizer still compares total bytes.

The profile v23-absolute excludes codec 24, preserving the prior codec
search (IDs 0..23). Older readers must use an appropriate compatibility
profile or be updated; container revision compatibility is separate.

## Validation

    python -m unittest discover -s tests -p test_compact_directory.py -v
    python compact_directory_benchmark.py --notes 2000
    python compact_directory_benchmark.py --notes 2000 --native build/native/ghx-native

The focused tests compare old and new headers with identical stored
stream bytes, force earlier numeric transforms and patched residuals
through codec 24, and check malformed lengths, descriptors, row counts,
truncation and trailing bytes. Native conformance tests exercise full
archives and native encoder output. Benchmark sizes include all archive
metadata and framing. Results on synthetic charts do not establish
superiority for arbitrary real charts or record-list eligibility.
