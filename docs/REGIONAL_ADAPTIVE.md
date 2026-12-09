# Adaptive regional model research (v0.36)

The earlier regional experiment compared equal contiguous ordinal regions.
Extra banks did not establish a general compression advantage. This
experiment keeps that baseline, adds per-block and per-column selection,
and accepts revision 4 and section-paged revision 6.

    python regional_models.py base.ghx --adaptive
    python regional_benchmark.py --notes 12000 --adaptive --block-target 4096

For K in 1, 2, 4, 8 (not exceeding the number of blocks, except K=1
for an empty chart), train K banks of five 256-symbol distributions.
Compare four policies for K>1:
* Implicit: bank floor(block ordinal * K / block count), no selector.
* Block: evaluate all K trained payloads, charge one selector byte.
* Column: choose the smallest rANS stream per column across K banks,
  charge two bytes containing five 3-bit selectors. Existing raw/DEFLATE
  alternatives remain available per column.
* Hybrid: choose the smallest complete payload among those three modes
  independently for each block. The hypothetical distinct one-byte codec
  tags identify the selected mode; no extra mode field is charged.
  The result reports the count of blocks selected by each mode.

The block selector is strictly less than K; the column selector has zero
high bit and all five IDs must be less than K. Ties use lower bank ID.
Hybrid minimizes payload bytes, not necessarily total file bytes (the
compressed directory can change). The complete archive cost is always
measured separately for each policy. The candidate only replaces the original payload when strictly smaller
including selector bytes. Both the reference trained decoder and the
independent trained inverse must reproduce the exact raw record bytes.
The ordered SHA-256 is checked against the independent source validator.

The counting sink accounts for all physical block headers, payloads,
selector bytes, compressed directory pages, directory entries, root
envelope, bank metadata, section page payloads and footer. The one-bank
cost exactly corresponds to the existing revision 5/7 writer. Multi-bank
costs are hypothetical: a nested bank root and one-byte hypothetical
codec tags 28/29 are used only in the size counter. No new file format is
published, and existing codec IDs and readers are unchanged. The reported
minimum includes the actual source and single-bank candidate; gains are
relative to that production minimum, not a deliberately weak baseline.

Synthetic stationary, contiguous regime-shift and interleaved-regime
fixtures probe when more banks might help. The per-column selection
may increase CPU cost and bank overhead can dominate. A measured
advantage on synthetic fixtures alone is not a release decision. A real
corpus and independently verified wire implementation are required before
assigning production codec/revision IDs.
