# Adaptive segmentation (v0.20)

No new wire codec or container revision. Every original note is still one
individual raw record; duplicates, order, exact values and metadata are
preserved. The segmentation decision uses actual compressed payload sizes
rather than guessing the compressibility of note distributions.

The existing block target is a maximum window target (one valid record
larger than the target remains indivisible). Within each completed window,
the optional adaptive search considers the record boundary nearest the
raw-byte midpoint. It also tests the nearest distinct section transition at the root of the search.
Both children must contain at least 1024 raw bytes. The midpoint search
recurses to depth two, trying at most thirteen encodings of subwindows
and producing at most four blocks per window. On ties, the
unsplit block wins. The estimated cost of a candidate is its exact stored
payload length plus 52 bytes per BLK1 header plus a 64-byte per-block
allowance for directory/index overhead. This allowance is a heuristic:
compressed manifest and page sizes are not additive. Actual per-block
temporal bounds are recalculated for each chosen child. No record can be
split or reordered. A fixed window remains an eligible candidate even
if the source is highly repetitive.

The optional complete-file strategy comparison tests both fixed and
adaptive segmentation at each requested block target and page width.
It retains the smallest complete validated archive, including the actual
index, metadata and framing sizes, not the estimated segmentation cost.
The search preserves the same note codec profile and index policy.
Ties prefer smaller block target, smaller page width, then fixed
segmentation. Python and native codec searches can differ. The result
reports the selected adaptive boolean. It does not claim optimality
outside the finite search space or across the two implementations.

## Commands

```sh
python ghx.py pack chart.json adaptive.ghx --profile absolute --indexed --compressed-manifest --adaptive-blocks
python ghx_paged.py pack chart.json adaptive-paged.ghx --profile absolute --adaptive-blocks
python ghx_paged.py optimize chart.json best.ghx --profile absolute --block-sizes 262144 1048576 4194304 8388608 --page-targets 0 64 256 1024 --optimize-segments
ghx-native pack chart.json best-native.ghx --profile absolute --indexed --compressed-manifest --workers 4 --optimize-layouts --optimize-blocks 262144 1048576 4194304 8388608 --optimize-segments
```

The Python flat CLI --optimize-segments uses the complete-file layout
optimizer with width 0, including adaptive compressed-manifest selection.
For native searches without --optimize-layouts the requested flat
manifest option is respected. --adaptive-blocks alone does not guarantee
a smaller complete file. It is mutually exclusive with
--optimize-segments. Existing default behavior stays fixed.

Adaptive compression uses additional CPU and temporary memory. Native
parallel jobs return an ordered group of blocks, maintaining deterministic
output across worker counts. With 16 block targets, 8 page widths and
both segmentation strategies, the maximum programmatic search has 256
complete file candidates, processed sequentially. Native CLI default
layout widths are 0,64,256,1024. The search aborts on a resource or
validation error rather than skipping a candidate. The existing block,
page and root resource limits still apply. Revision 3 remains experimental.

## Benchmark

```sh
python segment_benchmark.py --notes 20000
python segment_benchmark.py --notes 20000 --native build/native/ghx-native
```

The benchmark uses two bounded synthetic distributions, one homogeneous
and one mixed. It compares actual complete sizes, elapsed packing time,
and decoded record hashes for both flat indexed and paged archives.
It does not prove a gain on arbitrary charts. The fixture is not a real
record-list chart, and no external submission or engine integration
takes place. New entropy models are separate future work.

The targeted `segment_ieee_benchmark.py` tests a section with exact IEEE
binary64 decimal values followed by a section of ordinary decimals, using
Absolute. It measures the effect of allowing separate numeric transforms.
