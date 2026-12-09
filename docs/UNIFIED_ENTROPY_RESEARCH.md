# Unified entropy promotion gate (v0.51)

Research tags 31, 32 and 33 remain unassigned in production. A
hypothetical tag 34 dispatches to three existing research grammars
with a one-byte local variant ID. All dispatch overhead is charged.
There is no new note representation or multiplicity instruction.
Both research inverses must reconstruct every byte before a candidate
can enter the cost comparison.

For each original block, test high-precision order-zero columns,
contextual columns, and the shared-model partition search for each
of its three established transform modes. The context search can be
disabled for larger workloads. Select the least expensive complete
block payload, including the dispatch byte. Compare four independent
whole-file policies (one per family and unified) plus the original
source. Rebuild the grouped directory and root for each in a
CountingSink. The original source is eligible if smaller, and
the final whole-file policy is selected by measured cost rather
than assuming per-block greediness guarantees a global optimum.
No unsupported GHX archive is written.

The benchmark builds native Absolute archives at 20,000 notes across
six synthetic distributions and at 100,000 notes across four
redundant distributions. It compares both ordinary compact and
grouped Absolute files, independently verifies record counts and
digests, and reports source codecs and the winning experimental
policy. Context search is omitted at 100,000 notes to bound runtime.
This is not a full search of all production block targets, training,
section layouts or all possible compression algorithms.

Promotion requires a measured gain over existing production
compression, explicit wire specification, native inverse and
encoder, independent validation, malformed-input tests and
cross-platform conformance. Real-corpus and extreme-scale release
gates remain independent. Passing this benchmark alone does not
approve a new official codec.

## Measured v0.51 results

CI 48404087553 and reference suite 48404087437 passed. All ten native Absolute comparisons retained existing payloads. At 20k notes, ordinary compact Absolute sizes: identical 414, stacks 458, periodic 458, irregular 36535, skewed 503, correlated 2068 bytes. At 100k: identical 449, stacks 514, periodic 518, correlated 8174 bytes. No experimental tag is promoted. The next development instead improves production encoder throughput without modifying the wire format.
