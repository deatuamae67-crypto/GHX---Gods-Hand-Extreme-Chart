# Codec 18: residual plane entropy models (v0.14)

Codec 18 uses the binary column directory from BINARY.md and IEEE.md.
Modes 0, 1 and 2 are unchanged. Mode 3 is permitted only for numeric
columns. The directory's decoded stream is the mode 3 payload below.
Encoder uses outer byte codec 0 for this already compressed stream;
the existing outer codec allowlist remains valid. No change to GHX
container revisions, individual record representation, hashes or limits.

## Mode 3 stream

Four u8 fields: IEEE spelling style 0..1, predictor 0..5,
common residual low-zero-bit shift 0..63, number of byte planes
0..ceil((64-shift)/8). The previous IEEE word and modular gap start
at zero and are updated after every row.

Work with unsigned 64-bit words and modular arithmetic. Predictors
0..3 are identical to mode 2 (raw, XOR, first difference, second
difference). Predictor 4 uses modular first difference and predictor
5 uses modular second difference, followed by unsigned ZigZag
folding: (r<<1 mod 2^64) XOR (2^64-1 if bit 63 of r is set, else 0).
The inverse fold is (r>>1) XOR (2^64-1 if r is odd, else 0).
The encoder may remove low zero bits common to every residual, with
no quantization. It normally uses the trailing-zero count of the
bitwise OR of residuals (0 when all residuals are zero).

Planes occur low to high. Each plane has one u8 width w (0..8).
Width zero indicates that each row's byte is zero; no further
plane payload follows. Otherwise the plane has u8 byte codec,
canonical unsigned LEB128 stored size, and stored bytes. The exact
decoded size is ceil(rows*w/8). Allowed subcodecs: 0 (stored),
1 (DEFLATE), 7 (Zstandard), 9 (static byte rANS), 12 (conditional
byte rANS). Codec 12 uses the existing previous-high-nibble context
model; no additional syntax or arbitrary nesting is introduced.
Stored size must be positive, no larger than decoded size, and
decoded size must not exceed the ordinary 8 MiB block limit.

The decoded plane contains one w-bit unsigned byte symbol per row,
LSB first, with zero padding to a byte boundary. Width 8 is the
ordinary full-byte representation. Reconstruct each residual by OR
of the plane byte values shifted by shift+8*plane_index. Any overflow
past bit 63 is invalid. No trailing bytes may remain in the mode 3
stream. Apply inverse predictor, then update gap and previous.
Reproduce the exact IEEE decimal spelling using IEEE.md and expand
as ordinary tag-13 numeric literals. Nonfinite bit patterns,
oversized expanded columns and incorrect final sizes are invalid.

## Candidate search

Only columns with exact eligible IEEE spellings enter this search.
The six predictors compete; each plane independently compares
bit-packed and full-byte candidates, using stored, DEFLATE,
static rANS and optional Zstandard, plus conditional rANS for planes
of at least 512 decoded bytes. The search compares actual stored
payload sizes including framing. Absolute retains every v0.13
candidate, and only selects codec 18 if its complete block payload
is smaller and exact reconstruction succeeds. Use v13-absolute
for earlier readers. Candidate search is not globally optimal.
Python and native policies can differ.

The model is conditional within individual plane streams, not
between note fields. No complete notes are represented by
multiplicity or procedural generation. Width zero is a numerical
column coding decision; every row is reconstructed and validated.
No additional decompression permissions, note budget or block size
are introduced. Metadata compression and cross-field models remain
future work.
