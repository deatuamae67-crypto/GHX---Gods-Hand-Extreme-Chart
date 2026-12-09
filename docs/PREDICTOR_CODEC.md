# Codec 30 — high-order exact numeric predictors (v0.39)

A production-candidate block codec, independent of container revision,
with all previous IDs unchanged. IDs 28/29 remain unassigned (regional
research only). No new GHX wire revision. v38-absolute preserves the
previous Absolute search; Absolute includes codec 30 when strictly smaller
and its reference inverse reproduces the exact original bytes.

## Payload

Canonical unsigned LEB128 actual row count, then five descriptors
(section, time, lane, sustain, suffix), each subcodec byte (0 stored,
1 DEFLATE, 2 BZIP2, 3 XZ), canonical uLEB128 expanded and stored lengths.
Concatenate five payloads. Each expanded length >= rows; stored lengths
are positive and <= expanded; aggregate expanded length <=8 MiB.
Reject unknown subcodecs, missing/trailing data, noncanonical integers,
or incorrect exact sizes. No recursive codec 30 nesting is permitted.

Section is an explicit zigzag uLEB128 section delta per row from initial
zero. Suffix is a length-prefixed literal per row, including its initial
comma when present. Numeric streams start with a mode byte 0..11:
0..4 fixed order, 5..9 conditioned order 0..4, 10 adaptive global,
11 adaptive conditioned. Lane allows only 0..4 or 10. For adaptive
modes, before each group of up to 128 consecutive rows write one byte
order 0..4. Each numeric token begins with scale 0..12, followed by
canonical uLEB128 zigzag residual, or tag 13 followed by a length-prefixed
literal. Literals do not update numeric history. Every row has all three
tokens. No counts substitute for notes.

Maintain four most recent coefficients per scale and, for conditioned
modes, per lane context h (start 0; for each exact lane byte update
h=(31*h+b)&15). Decode lane before time/sustain. Order k is reduced to
the available history count. Predict by coefficients (), (1), (2,-1),
(3,-3,1), (4,-6,4,-1) applied most recent first. Residual is actual
coefficient minus prediction; signed residual must fit int64. Add
exactly, reject coefficient magnitude >10^18. Render coefficient at
the original scale with leading fractional zeros; negative zero and
other unsupported numeric spellings use literal mode. The enclosing
reader validates full note JSON and raw record SHA-256. All bounds and
individual record counts remain in force.

Python and C++ provide encoders/decoders; the standalone validator
implements an independent backward-difference inverse. Native arithmetic
uses sign/magnitude unsigned sums, not nonportable int128 or signed
overflow. Encoder orders that cannot represent a residual are discarded;
adaptive mode can choose another order for that group. Compression
choices include complete stream descriptors. Default Absolute only adds
a strictly smaller valid payload at the same block boundary. Full-file
optimizer is still required for comparing different layouts or boundaries.

    python ghx.py pack chart.json chart.ghx --profile absolute
    ghx-native pack chart.json chart.ghx --profile absolute
    python -m unittest discover -s tests -p test_predictor_codec.py -v

Focused conformance forces all twelve modes, checks lexical and duplicate
records, extreme residual arithmetic and malformed streams, and measures
real archives against v38-absolute. Production adoption remains subject
to successful CI, real chart measurements and the full release audit.
