# Codec 23 — patched numeric residuals (v0.23)

Codec 23 extends the binary directory of codec 22 with a new residual
representation. It preserves all earlier byte codecs, numeric modes,
predictors and exact lexical reconstruction rules. Only within codec 23,
fixed-point numeric mode 1 allows method 3, and IEEE mode 2 allows method
4. Earlier codec IDs reject those methods. The GHX header revisions,
block framing, note counts and SHA-256 integrity checks are unchanged.

The purpose is to avoid using a large fixed width for every value merely
because a few residuals have unusually large magnitudes. This is a
lossless representation of individual field values, not a way of storing
a note once and counting it multiple times.

## Chunk syntax

Use the existing chunks of up to 128 successive residuals. The number of
residuals in a chunk is inferred from the block row count; predictors
carry state across chunks as before. Each chunk contains:

1. One unsigned byte w, the low-bit width (0..64).
2. Exactly n low-bit symbols, each of width w, packed least-significant
   bit first as in codec 16, with zero padding to the next byte boundary.
3. Canonical unsigned LEB128 count E of residuals having nonzero high bits,
   with 0 <= E <= n. If w=64, E must be zero.
4. E pairs of canonical unsigned LEB128 position gap and high part.
   Positions are one-based, start from previous position zero, and advance
   by the positive gap (no duplicate or descending positions). The
   resulting position must be within 1..n. The high part is positive
   and must fit in 64-w bits. Reconstruct the residual by OR-ing
   high << w into the low bits at this position.

All entries must be consumed exactly. Reject overflow, excess count,
invalid positions, zero high parts, noncanonical varints, nonzero
padding, truncation and trailing bytes. The fixed-point and IEEE inverses
then use their existing range and exact rendering checks. Negative
values, signed zeros and duplicate records are preserved where applicable.
Width zero is a zero-bit low-part alphabet, not an instruction to
multiply any note count. Row cardinality is unchanged.

## Search

Try every low-bit width from 0 to 64 and choose the smallest *raw* chunk
representation including exception count, position gaps and high parts.
A histogram of bit lengths yields the exact cost without serializing all
65 candidate chunks. Let T(w) count residuals requiring more than w bits.
The high-part LEB128 cost is the sum of T(w+7k) over nonnegative k for
which w+7k < 64. Each positive gap costs one byte except the sole
exception at position 128 (two bytes). Exception count costs two bytes
only if E=128. Ties prefer smaller width.

The encoder offers this transform alongside the existing transforms.
As before, only a finite shortlist is passed to the expensive byte
compressors. The smallest patched transform is included even if it is
outside the ordinary four shortest candidates. Absolute retains all
v0.22 block candidates and accepts codec 23 only when its full payload
is smaller and exact reconstruction succeeds. v22-absolute restricts
the search to IDs 0..22. At fixed boundaries, this retains the previous
payload-size upper bound. The whole-file optimizer remains necessary
for comparing different index/layout/segmentation choices.

## Tests and benchmark

    python -m unittest discover -s tests -p test_patched.py -v
    python patched_benchmark.py --notes 2000
    python patched_benchmark.py --notes 2000 --native build/native/ghx-native

The focused tests compare the histogram cost against an exhaustive
serialization cost calculation, force both new methods with independent
decoders, and cover zero-width and 64-bit residuals, partial chunks,
outlier positions, exact decimal scale, IEEE extremes and malformed
exceptions. The full-file benchmark uses two deliberately sparse-outlier
distributions and one irregular control, plus supported THR representations
with identical individual records and metadata. No universal improvement
is assumed. This remains a synthetic benchmark, not real-chart certification.
External list evaluation and engine integration remain deferred.
