# Shared models and cross-column prediction (v0.50)

Hypothetical tag 33 is used only in a counting sink. It is not a
production codec. All note rows retain explicit section, time, lane,
sustain and suffix tokens, with exact lexical numeric spelling.

Three transforms are evaluated: the established five-column transform,
codec-30 fixed order (time 2, lane 1, sustain 1), and codec-30
lane-conditioned orders (time 2 and sustain 1 conditioned by lane,
lane order 1 independent). No new prediction grammar is required;
both established production inverses can reconstruct the transformed
streams. The research inverse independently parses groups and calls
the separate validator's existing inverse.

Each group concatenates the chosen columns' bytes in field order and
compresses the concatenation. This shares a single entropy model or
ordinary byte codec across the group. For every nonempty subset of
five fields (31 possible subsets), search stored, DEFLATE, raw LZMA2,
Zstandard and high-precision rANS; optional contextual coding is
available on singleton groups. The dynamic program finds the exact
minimum over all 52 partitions at fixed transform and per-group
candidate search. It charges the actual group descriptor and payload.
This is not a global optimum across every possible transform or codec.

Wire experiment: transform byte, row count, five decoded column lengths,
group count byte, sorted group descriptors (field bitmask, codec,
stored length), and group payloads. Masks partition the five fields
exactly, ordered by smallest member. Decoded group sizes derive from
column lengths. The independent inverse reconstructs the five streams
and then uses the established independent column/codec-30 inverse.

The complete candidate costs include existing block hashes, rebuilt
grouped directories and root. Three policies compare separate columns,
shared groups, and shared groups with alternative predictor modes.
Each retains existing block payloads unless strictly smaller. Complete
archive sizes can differ slightly due to directory compression, so the
source is still an eligible final result. Research transformed stream
budget is 2 MiB to bound the subset search's memory; ordinary GHX limits
are unchanged. Unsupported candidates are skipped, not silently emitted.

Benchmarks: 1,500 notes with contextual singleton search and Absolute
baseline; 20,000 notes with high precision order-zero group search.
Six synthetic distributions; no claim of real corpus or trillion-note
performance. No engine integration. Native codec integration requires
demonstrated gains, security and interoperability validation.

## Measured v0.50 results

CI 48401437274 passed. At 20,000 notes, focused / separate / shared / joint hypothetical bytes: identical 467/467/467/467; stacks 574/573/516/516; periodic 574/564/513/513; irregular 45795/45795/45795/45795; skewed 573/573/573/573; correlated 2973/2837/2784/2732. No gain against the 1,500-note grouped Absolute baselines. A unified promotion gate now compares all families against native Absolute at larger sizes; see [UNIFIED_ENTROPY_RESEARCH.md](UNIFIED_ENTROPY_RESEARCH.md).
