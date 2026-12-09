# Higher-order predictor research (v0.37)

The existing numeric predictors include absolute values, first and second
differences, XOR, patched residuals and lane/suffix contexts. This experiment
adds third/fourth-order finite-difference extrapolation and optional order
selection every 128 rows, preserving decimal lexical spelling.

For order k, predict from the most recent k fixed-point coefficients
using alternating signed binomial coefficients (lower order until history
is populated). State is separate per decimal scale, optionally per
16-slot lane hash. Unrepresentable tokens are stored literally and do
not update state. All rows retain one token per numeric field, including
zero residuals. Every token carries its scale or literal tag; no
multiplicities, note generators or run commands are introduced. A
candidate with an out-of-range unsigned residual is unavailable.

Twelve numeric stream modes: 0..4 fixed orders, 5..9 lane-conditioned
orders 0..4, 10 global adaptive, 11 lane-conditioned adaptive. Adaptive
chunks charge an explicit order byte; select by total raw residual
encoding length for that chunk. Each candidate column then selects raw
or DEFLATE, optionally BZIP2 and XZ, accounting for its codec/length
directory. Lane columns never depend on lane context. Exact original
suffixes and section deltas are retained. The candidate must pass both
the reference inverse and a separate backward-difference implementation
using the independent existing record inverse.

    python predictor_research.py base.ghx --maximum
    python predictor_benchmark.py --notes 3000 --profile balanced

The evaluator accepts compact revisions 4/6, compares fixed, conditioned
and adaptive policies, and accounts for complete serialized archive costs,
including page offsets, section metadata and root/footer. Codec 30 is
only a hypothetical one-byte tag used in the counting sink; no production
codec or wire revision is assigned. Baseline is the actual input archive,
not an assertion that the input is globally optimal. The existing
trained revision 5/7 comparison remains a separate experiment. Benchmark
fixtures cover polynomial, lane-conditioned, changing-order and irregular
control data. No synthetic improvement alone establishes real-world
advantage or external record eligibility.
