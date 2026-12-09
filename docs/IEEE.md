# GHX codec 17 — exact IEEE binary64 lexical columns (v0.13)

Codec 17 uses the codec 16 directory and all existing modes (see BINARY.md).
Numeric columns (time, lane, sustain) additionally permit mode 2. Codec IDs
0–16 and container revisions are unchanged. The new transform reproduces
exact bytes of each canonical raw record, not merely equal floating-point
values. One individual record is still reconstructed per note. The byte
codec allowlist, row count checks, expanded column limit and output bounds
are the same as codec 16.

## Mode 2 stream

Three u8 fields: spelling style (0 or 1), predictor (0..3), residual method
(0..3). Then the residual chunks, each containing exactly min(128, remaining
rows) values. The previous binary64 word and modular gap start at zero and
persist across chunks.

Treat each finite binary64 bit pattern w as an unsigned 64-bit integer.
Predictor 0 stores w; predictor 1 stores w XOR previous; predictor 2 stores
w-previous modulo 2^64; predictor 3 stores w-previous-gap modulo 2^64.
The inverse applies the corresponding XOR or modular addition. Update
gap = w-previous modulo 2^64, previous = w after each row.

Residual method 0: a u8 bit width 0..64 followed by LSB-first packed
residuals. Method 1: a u8 byte width 0..8 followed by byte planes (low byte
first, rows in original order). Method 2: one canonical unsigned LEB128
per residual, at most ten bytes and at most 2^64-1. Method 3: each chunk
starts with a u8 method 0..2, followed by that method's payload. Width zero
represents a zero residual for each row in the chunk. Bit padding must be
zero. Consume the entire stream exactly.

## Exact spelling

Exponent bits E=2047 are invalid (nonfinite). For finite w, sign comes
from bit 63. Let M be the low 52 fraction bits plus 2^52 if E is nonzero.
Let p = (E if nonzero else 1)-1075. The value is sign*M*2^p.
For M=0 output 0 or -0 according to sign. Otherwise remove factors of two
from M while p<0. If p>=0, output the signed integer M*2^p. If p<0, form
the decimal digits of M*5^(-p) with decimal point position len(digits)+p.
Style 1 always uses fixed notation; if the point is at/before zero, prefix
0. and the required zeroes. Style 0 does the same except when adjusted
exponent (point position minus one) is less than -6, when it emits one
leading digit, optional decimal point and remaining digits, uppercase E,
and the signed negative exponent with no leading zeroes. These rules
match exact Decimal.from_float canonical/fixed rendering.

Render each value as a legacy numeric literal token (tag 13, LEB128 byte
length and text). Enforce existing 8 MiB expanded five-column bound and
exact final raw size; no extra bytes allowed. The independent Python
validator renders using integer arithmetic, and the native implementation
uses base-1e9 limbs. Neither relies on floating point formatting.

## Encoder eligibility and search

The encoder proposes binary64 words by parsing original tokens, then
compares exact rendering with the original byte sequence. All tokens in
a mode 2 column must share a valid style. Otherwise the column uses mode
0 or mode 1. No rounding, NaN, infinity, approximate decimal equality or
arbitrary loss of spelling is allowed. IEEE values represented with
unsupported spellings also retain the previous codec candidates.

The finite search examines four predictors and four residual methods,
then byte-compresses a shortlist of promising streams. The adaptive
method chooses the smallest uncompressed chunk encoding. The default
Absolute profile compares codec 17 with all prior candidates, verifies
exact reconstruction before selection and never chooses a larger block.
v12-absolute freezes the previous search. Older readers cannot decode
ID 17. This transform does not change archive metadata, note budgets,
block limits or record-list eligibility.
