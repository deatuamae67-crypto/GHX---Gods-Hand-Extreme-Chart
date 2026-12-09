# Contextual high precision research (v0.49)

Tag 32 is hypothetical and only used for whole-file size estimates in
a counting sink. It is not a production codec. Each byte undergoes one
rANS transition; no repeat instructions, multiplicity or procedural
note generation are defined. The order-zero model (research tag 31)
and conventional byte codecs remain candidates for each column.

Static models condition on the preceding one, two or three bytes,
hashed to 16 buckets. The most populated buckets receive independent
tables (2/4/8/16 budget); all others share a fallback model trained on
their bytes. When every observed bucket is selected, the mandatory
fallback is trained on the whole stream. Positive frequencies and
ascending-symbol canonical tables are used throughout, as in v0.48.
The model is static within a column and re-trained for each block.
This is not yet a per-row adaptive predictor or cross-column model.

Wire experiment: order, precision, selected context count (three
bytes); fallback table; sorted selected context IDs and their tables;
five-byte initial state and renormalization bytes. Table format is
the v0.48 alphabet size and symbol/frequency pairs with inferred last
frequency. The independent inverse calculates the context using three
separate preceding bytes and independent interval search. Every table
and descriptor is charged in the final cost.

The benchmark compares actual focused GHX with order-zero and contextual
hypothetical costs, plus Absolute grouped baselines at 1,500 notes.
A 20,000-note comparison uses a reduced search of 12/16 precision and
4/16 context budgets (order-zero still searches all four precisions).
The exhaustive small fixture also tests 20/24 precision and 2/8 context
budgets. All source notes are written individually and verified.
The sixth distribution adds time/lane/sustain correlation. Only a
strictly smaller block payload is counted; complete paged/grouped
overhead is recomputed. The original source is eligible if smaller.
No claim of production gains, record eligibility or real-corpus
performance is made until supported by measurements.

## Measured v0.49 result

CI 48394429841 and reference suite 48394430039 passed. At 20,000 notes, focused GHX / order-zero / contextual costs: identical 467/467/467, stacks 574/565/565, periodic 574/556/556, irregular 45795/45795/44833, skewed 573/573/573, correlated 2973/2827/2827 bytes. Context alone improved the irregular case; no improvement over grouped Absolute at 1,500 notes. All results remain hypothetical. See [SHARED_MODELS_RESEARCH.md](SHARED_MODELS_RESEARCH.md).
