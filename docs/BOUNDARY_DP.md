# v0.142 — bounded dynamic-programming boundary search

Research only, using unchanged GHE6 payloads and revision-4
block framing. Each occurrence remains individually serialized.
The source is partitioned into bounded merged parents as before.
The existing v0.141 boundary proposals provide the candidate
nodes. Every edge belonging to any original proposal is kept.
Additional admissible intervals are selected deterministically
by increasing ordinal length, up to 128 evaluated edges per
parent. Edges preserve order and minimum segment length;
the unsplit parent is always eligible. A budget insufficient
for all baseline edges is rejected rather than silently dropping
the baseline. With at most 30 proposed cuts from the two
independent cut lists, there are at most 32 nodes. The existing
parent extent and alphabet bounds remain in force.

Every evaluated interval uses actual GHE6 encoding and exact
byte-for-byte inverse comparison. Edge cost is the complete
payload plus the existing physical block header (33 bytes and
two canonical varints). The DAG dynamic program minimizes sum
of edge costs, breaking ties by fewer blocks, then lexicographic
ordinal path. It is optimal within this evaluated graph, not
over arbitrary positions, page strides, or whole archive costs.
The selected score cannot exceed the previous five local
proposals. Global directories, index, root metadata and trailer
are excluded; no whole-file monotonicity claim is made.

Only scalar costs are retained from the trial encodings.
Winning intervals are encoded again, checked against their
measured costs and verified against the ordered source bytes
and count. This trades additional encoding work for avoiding
retention of every candidate payload. No process memory cap
or constant-time complete encoding claim. No new note grammar,
codec, archive version or engine change.

## Local verification and measurements

The exact six-module GHE subset recovered in v0.140 was used;
Git blob hashes were confirmed again. Fifteen unittest methods
passed (eleven previous and four new). New tests compare the
DAG optimizer against exhaustive path enumeration on small
graphs, enforce edge budgets and mandatory baseline retention,
check tie and unreachable cases, and verify real encoded
payloads and the previous local proposal baseline.

Eight synthetic 20000-note fixtures, source spans of 1024
records, fixed 65536-slot ID page stride:

| Fixture | Local baseline B | DAG B | Evaluated edges |
|---|---:|---:|---:|
| identical | 75 | 75 | 1 |
| uniform 256 | 20526 | 20526 | 1 |
| unique | 9009 | 9009 | 46 |
| sections | 113 | 113 | 3 |
| phase | 19782 | 19782 | 36 |
| shifted | 15395 | 15395 | 3 |
| mixed | 11249 | 11249 | 15 |
| heterogeneous | 7624 | 7549 | 36 |

The heterogeneous fixture contains eight sections of 2500
records, with nominal alphabets 1,1,128,128,1,1,1,128.
The selected path uses cuts at 7500 and 10000 (three blocks).
It saves 75 B (0.984%) over the best previous local proposal.
Seven ties, one improvement. Aggregate 83773 -> 83698 B.
All measured parent graphs were complete within the budget;
the separate budget test covers truncated graph selection.
141 distinct interval encodings plus 22 selected re-encodings
were exactly inverted. The selected blocks account for
160000 source occurrences with matching ordered SHA-256.
Total local benchmark duration approximately 27.1 s across
the eight fixtures; not a general time guarantee.

Exact tested/published Git blobs:
- boundary_dp_research.py 5314f8718485ba53361a6505ee65cd22d5a5c48a
- boundary_dp_benchmark.py 0e99cda1d5fbee410706d0a57561693e75c73369
- tests/test_boundary_dp.py 4adf92dc8b19ae3efdbb7fc08740eef79a47221a

Reproduce:
    python -m unittest discover -s tests -p test_boundary_dp.py -v
    python boundary_dp_benchmark.py

The dedicated standalone Linux workflow is configured.
Previous complete archive workflows 49012473074, 49008947637
and 49003044127 remained queued at inspection. The complete
repository checkout and GHXO integration are not validated
locally. No production promotion, new minimum compressed
payload, external record-list approval or engine/fork change.
