# Explicit record dictionary research (v0.77)

Hypothetical tag 35 is NOT a production codec. Mode 0 stores a dictionary
of exact section+note bytes; mode 1 stores exact note bytes and one
explicit u32 section per record. Each dictionary entry has a u32 byte
length. Body starts with u32 record count and u32 dictionary count,
followed by entries, optional section column and packed IDs in source
order. ID width is max(1, ceil(log2(distinct entries))). Every row has an
ID, including identical adjacent notes; there are no repeat counts or
procedural note generators. This is a dictionary-based serialization
followed by ordinary lossless byte compression, not a claim that external
record lists accept the representation.

Outer header: mode u8, byte codec u8 (0 raw, 1 zlib, 21 raw LZMA2),
decoded body length u32. All lengths bounded by 8 MiB except individual
notes bounded by 1 MiB. Both independent inverses check exact extent,
dictionary uniqueness, first-use order, valid IDs, zero padding, full
dictionary use and output length. The research compares every eligible
candidate against the already compressed source block, then uses the
ordinary/grouped page spool and CountingSink to charge complete archive
serialization length (including directories, root and footer). No tag-35
archive is written or accepted by production readers. Both baseline
archives are independently validated and the original ordered digest
rechecked. If the total hypothetical size is not lower, keep existing GHX.

CI includes unit tests and current native Absolute baseline comparisons
at 20k notes (identical/stacks/periodic/irregular) and 100k (identical/stacks).
No promotion or compression gain claimed before results; no engine
integration or external record list evaluation. 10M/100M pipeline scale
tests still unexecuted.

## v0.78 production integration (CI pending)

The v0.77 research gate passed. Whole-archive counting results (existing -> hypothetical): 20k identical 414 -> 394 B, stacks 446 -> 446, periodic 445 -> 445, irregular 36535 -> 36535; 100k identical 449 -> 412, stacks 514 -> 514. No experimental archives were emitted in that gate. Both v0.76 native tuning suites passed, zero size gain in five 4000-note fixtures.

Codec 35 now has native and Python encoder/decoder dispatch and a separate independent validator. The grammar above is unchanged; the historical v0.77 restriction on production emission is superseded by this development integration. Absolute offers 35 only when strictly smaller than the prior chosen payload. Earlier compatibility profiles do not emit it. Native and Python journal allowlists, package modules and security seed coverage are updated. Cross-language tests force both modes and byte codecs, compare real complete GHX archives, reject malformed inputs, test native resume and measure actual sizes. New readers required for files using 35; no container revision increment. Integration tests and sanitizer results pending. External record-list acceptance is not established.

## v0.79 conformance follow-up

15 of 16 v0.78 workflows passed; native conformance failed on Linux and Windows on a fixture with section ordinals outside its two-section metadata. Corrected the synthetic archive helper to provide sufficient section skeletons and added independent full archive validation. Rerun pending. See [FIELD_DICTIONARY.md](FIELD_DICTIONARY.md) for further experimental compression; no change to the codec 35 wire grammar.
