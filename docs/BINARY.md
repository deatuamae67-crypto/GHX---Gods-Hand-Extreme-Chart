# GHX codec 16 — binary predictive columns (v0.12)

The GHX container revisions and note-record framing are unchanged. Codec 16
is a lossless block transform. Its inverse restores the exact original bytes
of every note record, including section index, JSON numeric spelling and
extra fields. No note multiplicity, repeat command or procedural chart
representation is introduced. Existing codec IDs 0–15 are unchanged.

## Directory

A canonical unsigned LEB128 row count is followed by five directory entries
in the usual section/time/lane/sustain/suffix order. Each entry is u8 mode,
u8 byte codec, canonical unsigned LEB128 decoded stream size and stored size.
The five payloads follow sequentially. Allowed byte codec IDs are 0,1,2,3,7,
9,12,13 (no recursive containers). Mode 0 is an ordinary v0.2 column token
stream. Mode 1 is the binary numeric stream below and is permitted only
for time, lane and sustain. Every stored size is positive and no larger than
its decoded size, which is at most 8 MiB. No trailing data is permitted.

## Numeric stream (mode 1)

Four u8 fields: common decimal scale S (0..12), spelling style (0..2),
predictor (0..3), residual method (0..2). Then a canonical uLEB128 positive
common factor F (1..10^18). Spelling style 0 uses no extra bytes and removes
insignificant fractional zeros from each restored coefficient. Style 1 has
one u8 original scale for all rows. Style 2 has one four-bit original scale
per row, low nibble first, with zero unused high nibble for an odd row count.
All original scales are at most S. Negative zero, exponent notation, and
values outside the fixed-point profile use mode 0 instead.

The common-scale coefficient C is the original exact decimal coefficient
multiplied by 10^(S-original scale). |C| <= 10^18. F divides every C; writers
normally choose the greatest common divisor of their absolute values (1 for
an all-zero column). The predicted integer v = C/F has |v| <= 10^18.
Initial previous value and gap are both zero. After every row, set gap to
v-previous and previous to v. State persists across chunks.

Predictor 0 predicts 0; predictor 1 predicts previous; predictor 2 predicts
previous+gap. Residual r is ZigZag(v-prediction), mapping x>=0 to 2x and x<0
to -2x-1. Predictor 3 uses XOR of the two's-complement 64-bit patterns of
v and previous. Residuals are unsigned 64-bit.

## Residual chunks

Each chunk contains exactly min(128, remaining rows) residuals and begins
with a u8 parameter:

- Method 0: bit width 0..64. Pack each residual at that width, least
  significant bit first, into a contiguous byte stream. Width zero encodes
  zero for each known row.
- Method 1: Golomb–Rice parameter k=0..63. Each residual is encoded as q
  zero bits followed by one bit, followed by its k low bits (LSB first),
  where q=r>>k. q must be at most 127 and the reconstructed unsigned
  residual must fit 64 bits.
- Method 2: byte width 0..8. Store the least-significant byte of every
  residual, then the second least-significant byte of every residual, etc.

Each bit-packed or Rice chunk ends on a byte boundary; unused high bits
must be zero. There are no additional chunk counts. Byte width zero means
zero for each row in the chunk.

Restore the signed predicted integer with checked arithmetic and multiply
by F, checking the coefficient bound. Reproduce the original scale by
removing exactly divisible powers of ten; style 0 removes all possible
fractional zeros. Render the coefficient in ordinary fixed decimal notation
(no leading zeros except before the decimal point). Expanded numeric tokens
are equivalent to ordinary v0.2 tag-13 literal tokens. Expanded five-column
representation including its 24-byte header must fit 8 MiB; the ordinary
column inverse checks row count, exact consumption and final raw size.

## Encoder selection

The Absolute encoder tests this optional transform along with all previous
candidates, selecting only smaller payloads that reproduce the original
bytes. Numeric streams compete independently against legacy tokens.
The current encoder uses a finite search over the twelve predictor/method
pairs, then byte-compresses a shortlist. This is not a claim of optimality.
The Python and native implementations may choose different candidates.

The binary integers are exact fixed-point coefficients, not IEEE 754
floating-point bit patterns. A dedicated reversible IEEE binary64 lexical
transform is not part of this revision. High precision values that do not
fit the profile are preserved by existing codecs. The block, manifest,
record and note-count limits remain unchanged.
