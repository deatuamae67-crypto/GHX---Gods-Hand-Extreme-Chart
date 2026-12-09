# High-precision entropy research (v0.48)

Hypothetical codec 31 is used only in a CountingSink. No GHX archive with
this tag is emitted. All existing chart records and original five column
tokens are retained, including duplicates. The experiment operates on
bytes, not note-level repeats, run counts, aliases or generators.

A static byte rANS model uses 12, 16, 20 or 24 precision bits with a
31-bit lower normalization threshold and five-byte initial state.
The model reserves a positive frequency per observed symbol, plus a
nonzero alternative for a one-symbol stream. Frequencies use largest
remainder normalization, with ascending symbol order as the tie break.
The last frequency is inferred from the required total. Every byte
undergoes the rANS state transition, including zero residual bytes.
This can represent near-constant streams with very few coded bits.
No zero-bit constant-column shortcut is defined.

The proposed per-column stream starts with precision, canonical uLEB128
alphabet size, ascending byte symbols and canonical uLEB128 frequencies
except the last, then a five-byte little-endian state and renormalization
bytes. Decode uses binary search over at most 256 intervals rather than
a table of 2^24 slots. The independent inverse reconstructs columns
without importing the proposed encoder, then uses the independent
column inverse. Both require exact state termination and input extent.

For each column the experiment compares stored, DEFLATE, raw LZMA2,
Zstandard and all four precisions. It charges every descriptor byte.
Only blocks with strictly smaller payloads replace the source in a
counting sink, preserving full per-block hashes, original row counts
and group directory layout. The sink writes no actual archive. The
final reported hypothetical bytes include recalculated page/root
overhead, not just payload savings. The actual existing GHX source
remains eligible if smaller. A measured gain is not a production codec.

Benchmarks: 1,500-note focused and Absolute baselines, plus 100,000-note
focused baselines with 64 KiB and 8 MiB blocks. Five synthetic distributions
include a rare-exception workload. Larger Absolute tests and native
conformance remain pending. A zero-order entropy model alone is not
a bound on chart compression; all results depend on the input.

## Measured v0.48 result

CI 48393293591 passed. At 100,000 notes and 8 MiB target, focused GHX / hypothetical size: identical 634/579, stacks 769/665, periodic 770/652, irregular 220525/218791, skewed 1224/1224 bytes. No improvement on the 1,500-note grouped Absolute baselines. All are cost estimates for tag 31; no unsupported archive emitted. Precision 16 was selected on several large columns. See contextual follow-up in [CONTEXT_PRECISION_RESEARCH.md](CONTEXT_PRECISION_RESEARCH.md).
