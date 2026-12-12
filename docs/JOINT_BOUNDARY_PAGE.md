# v0.143 — joint boundary and page-size research

Standalone GHE6 encoder policy; no new wire mode, note grammar
or GHXO revision. Retains the v0.142 graph and every mandatory
baseline edge. For each edge, compute exact dictionary width,
then consider eligible strides 4096, 16384, 65536. If none are
eligible, use the largest admissible smaller supported stride
(256 or 1024). Equal single-page geometries retain the largest
representative. The search is deliberately not exhaustive over
all possible page sizes. The cap is 384..98304 bytes of expanded
packed IDs per page, not total memory or measured latency.

Compare the best edge payload plus physical block header against
the largest admissible stride on the same graph. Ties in each
edge prefer a smaller expanded page, then smaller stride.
Dynamic programming minimizes framed size. Retain scalar
costs/settings between edges and re-encode selected intervals.
Check actual inverses, note counts, ordered SHA-256 and repeated
costs. This guarantees no increase versus the fixed-largest
policy on the evaluated graph, not versus arbitrary partitions
or complete GHXO archives. At most 128 edges, each with at most
three candidate strides. No whole-file optimum claim.

## Actual local results

Exact six-module GHE codec subset and v0.142 DP sources have
matching repository Git blob hashes. Three new unit tests
passed, covering stride eligibility, invalid inputs, exact
record inversion and actual expanded page lengths at 384-byte
and 4096-byte caps.

Ten synthetic fixture/cap trials:

| Fixture | Notes | Cap B | Largest admissible B | Joint B | Selected peak page B |
|---|---:|---:|---:|---:|---:|
| identical | 20000 | 98304 | 75 | 75 | 2500 |
| identical | 20000 | 4096 | 75 | 75 | 2500 |
| uniform | 20000 | 98304 | 20526 | 20526 | 20000 |
| uniform | 20000 | 4096 | 20538 | 20538 | 4096 |
| shifted | 20000 | 98304 | 15395 | 15395 | 7500 |
| shifted | 20000 | 4096 | 15407 | 15407 | 3072 |
| heterogeneous | 20000 | 98304 | 7549 | 7549 | 10000 |
| heterogeneous | 20000 | 4096 | 7586 | 7586 | 4096 |
| alternating entropy | 65536 | 98304 | 33239 | 33239 | 65536 |
| alternating entropy | 65536 | 4096 | 35038 | 35038 | 4096 |

Framed size includes GHE6 payload and exact revision-4 block
headers, not global directory, index, root metadata or trailer.
Ten ties; no storage improvement from joint stride search over
the largest admissible stride for these fixtures. Lowering the
cap from 98304 to 4096 bytes in the uniform example costs 12
bytes (0.0585%) and reduces peak expanded packed ID page from
20000 to 4096 bytes. Alternating-entropy example costs 1799 B
(5.41%) while reducing its peak page 16-fold. This is a page
extent bound, not a measured total reader memory reduction.

131 candidate encodings across 84 edges, 16 winner re-encodings,
291072 selected occurrences (including both caps), all exact
inversions and ordered-record hashes verified. Sum of measured
trial times 34.60 s; benchmark invocation was interrupted by
the local timeout after nine complete trials; final trial was
completed separately with the identical benchmark function.
Three new tests ran successfully in 1.18 s. No claim that all
prior regression tests were rerun in this turn.

Tested/published Git blobs:
- joint_boundary_page_research.py be5a6f16db0bbd7d0054c5cf523994eec3b17c9b
- joint_boundary_page_benchmark.py 5cd4952eabd97dafc78d4041f8dc099437aac0da
- tests/test_joint_boundary_page.py d00c0113ac16acd2f1c282a18395285264a641a5

Reproduce:
    python -m unittest discover -s tests -p test_joint_boundary_page.py -v
    python joint_boundary_page_benchmark.py

The extra search produced no size improvement, so it remains
standalone and is not added to the main archive encoder. Full
GHXO workflows 49012473074, 49008947637, 49003044127 remained
queued at inspection. No complete archive validation, new
compression minimum, production promotion or engine/fork change.
