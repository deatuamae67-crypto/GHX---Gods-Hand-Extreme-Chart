# Partial shared dictionary research (v0.81)

Hypothetical tag 38 uses the unchanged GXD1 bank grammar of tag 37.
Its block body begins with u32 row count and optional u32 section per
row (bank mode 1), then one fixed-width ID per record, then a literal
stream. Width is max(1, bit_length(bank count)); IDs 0..count-1 refer
to exact bank keys, ID count indicates a literal. Each literal is a
u32 length and exact key bytes (section+note in mode 0, note in mode 1).
Literals occur in ID-stream order. No repeat counts. Zero padding,
no extra literals, no escape for a key already in the bank. All
body and block extents bounded by 8 MiB, note 1 MiB, bank 1 MiB.
Existing raw/DEFLATE/raw LZMA2 compete including framing. Empty
coverage is not encoded. Two bounded inverses verify exact bytes.
The evaluator charges the entire bank, physical frames, offsets,
directories, root and footer for both research tags independently.

The new gate compares actual native Absolute at 64 KiB, 256 KiB and
8 MiB targets, including grouped directory candidates, on 20k notes;
100k repeated vocabulary and 1% outliers at 256 KiB and 8 MiB.
The 1%/10% outlier fixtures use unique exact notes interspersed with
a recurring vocabulary. This tests whether shared banks beat larger
ordinary blocks, not just small-block comparisons. It is a finite
layout grid, not global optimality or evidence about actual record
charts. Tag 37/38 variants are not published as GHX, and no new
production ID or revision is introduced. CI pending.

v0.80 results at fixed targets: 20k identical 946->834 B, stacks
1160 unchanged, periodic 1481 unchanged, irregular 37327 unchanged,
repeated vocabulary 84974->19261 B; 100k identical 1197->1014 B,
stacks 1756 unchanged, repeated vocabulary 161982->79584 B.
These results include bank cost but are not compared to globally
optimized block sizes. The v0.79 reference/dictionary workflows
passed; native conformance still running at inspection.
