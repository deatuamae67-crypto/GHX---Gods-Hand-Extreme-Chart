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

## v0.82 — escape-width-aware bank search

The corrected v0.81.1 fixture independently checks actual full/partial
coverage per physical block and exact source digest. Its three focused
tests passed on Ubuntu; the large benchmark was still running when
inspected.

Tag 38 needs ceil(log2(K+1)) bits for K dictionary entries (at least
one bit), because one symbol is reserved for literals. For example, 63
entries need six bits, 64 need seven. Removing a rare key can save ID
bits but costs exact literal bytes; outer byte compression and bank
framing may reverse the result. The opt-in search retains all three
old bank limits and tests 1,3,7,15,31,63,127,255,511,1023,2047,4095
as additional limits. Actual trained bank sizes may be smaller.
Each candidate is counted in full and two inverses verify every
encoded block; no change to the record grammar or production codec IDs.

```sh
python partial_record_dictionary_benchmark.py --native build/native/ghx-native --notes 20000 --cases repeated-vocabulary outliers-1 --targets 65536 262144 --width-search
```

The benchmark prints individual candidate costs and actual bank sizes.
Compare against an otherwise identical run without --width-search.
This opt-in experiment increases compute and temporary spool use;
it is a finite search and not a universal compression gain. The new
boundary and candidate-retention tests and benchmark are pending CI.

## v0.83 — mixed block policy

For every trained bank the evaluator now optionally counts a third
complete archive layout. Every physical block independently competes
between its existing production payload, tag 37 (full dictionary)
and tag 38 (literal escapes). It pays for one shared bank, not two.
Ties keep the existing payload, then the first research candidate.
Both research inverses run before selection. The counting sink writes
the real hypothetical numeric tag (37 or 38); "mixed" is only a report
label, not a wire codec. No extra block-level selector is necessary.
Candidate payloads are cached for only the current bank and block;
the extra counting layout does not repeat the expensive encoders.

The benchmark includes separate full, partial and mixed policy sizes
and counts of each selected physical tag. Directory offsets and footer
compression can change, so the lowest payload sum need not imply the
smallest complete archive. The overall best includes all earlier
candidates, and the original source remains the fallback.
Selection and integration regressions test tie handling, row count,
source digest, unchanged separate candidates and single-bank accounting.
No promotion or measured gain is claimed until CI completes.
