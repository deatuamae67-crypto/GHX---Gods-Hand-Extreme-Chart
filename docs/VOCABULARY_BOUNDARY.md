# v0.141 — local vocabulary boundary research

This standalone experiment proposes block boundaries from local
dictionary changes. It uses the unchanged GHE6 encoder/decoder and
the existing revision-4 block framing cost. No new note grammar,
repetition instruction, wire tag or archive revision. The full
GHXO builder and the previous eight-policy selector remain unchanged.

Each input parent is produced by the existing merged partitioner
and bounded to 4 MiB raw bytes and 4096 complete keys. Each record
is individually parsed. Candidate cuts occur at section changes
or through comparison of 256-record vocabulary windows. Two
anchor windows surrounding a middle window are compared by exact
set Jaccard overlap <= 1/4. The middle window is scanned for the
cut minimizing the number of keys absent from the respective
left/right anchor. Nearby proposals (within two window lengths)
may replace the previous cut only when anchor overlap strictly
improves. This is a bounded heuristic, not general change-point
optimality. Proposals require at least 1024 records per segment,
except an unsplit parent that is shorter. The cap is 15 cuts per
policy. Full windows only; late or gradual changes can be missed.

Five local proposals: unsplit, section, turnover, section pairs
and turnover pairs. Pair proposals retain every second cut.
Identical cut sequences are deduplicated. Every distinct ordinal
range is encoded with the exact GHE6 codec, and its inverse is
compared byte-for-byte. The cache is confined to the current
parent and is not serialized. Every output occurrence still
has one nonempty ID. The ranking metric is the sum of actual
GHE6 payload sizes plus 33 bytes and two varints per physical
block header. Unsplit is the first candidate and wins ties.
This does not include global directory, index, chart metadata,
or trailer, and therefore is not a guaranteed whole-file gain.
No total RSS or time bound is claimed; multiple ranges are
retained for each bounded parent.

## Actual local measurements

The exact six-module GHE codec subset recovered at v0.140 was
used, with matching Git blob hashes. Eleven Python unit methods
passed (eight previous partition tests and three new tests).
The new cases cover exact section cuts, same-section turnover,
cut and alphabet bounds, malformed records, exact payload
inversion and deterministic size selection.

Six 20000-note fixtures, source blocks of at most 1024 records,
fixed 65536 ID page stride. The first five reference grid sizes
were remeasured before refinement; the sixth grid was measured
separately. Final local proposals measured again on all six:

| Fixture | Best eight-policy grid B | Local boundary B | Selected | Distinct encoded ranges |
|---|---:|---:|---|---:|
| identical | 75 | 75 | unsplit | 1 |
| uniform 256 | 20526 | 20526 | unsplit | 1 |
| unique | 9009 | 9009 | unsplit (5 parents) | 33 |
| sections | 113 | 113 | unsplit | 3 |
| phase | 19782 | 19782 | section_pairs | 13 |
| shifted | 16597 | 15395 | turnover | 3 |

The shifted fixture has two disjoint 64-key vocabularies,
10000 records each, in the same section. The initial prototype
cut at 9984, producing 16641 B. Refined overlapping detection
locates the exact boundary at ordinal 10000 and obtains two
blocks, 15319 B payloads plus 76 B headers. Simple merging
produced 17669 B; the best prior grid result was 16597 B.
Improvement over that grid: 1202 B (7.24%). Five ties and one
win across the six synthetic fixtures. All 54 distinct final
range encodings recovered their raw input exactly; selected
blocks represent 120000 verified original occurrences in total.
Not a real-chart corpus or a complete archive comparison.
The final local boundary search measurements total approximately
7.29 seconds, excluding baseline grid measurements; single
local timings are not general performance guarantees.

Exact tested/published Git blobs:
- vocabulary_boundary_research.py a1ac572f9d73853289e1cfcc4d0c740913a1831c
- vocabulary_boundary_benchmark.py e8b98ecfdf19b34dd2cf6c416dd14a3985521d68
- tests/test_vocabulary_boundary.py 4cd056d5a7a2197660bf0479d9045190cdef5c77

Reproduce:
    python -m unittest discover -s tests -p test_vocabulary_boundary.py -v
    python vocabulary_boundary_benchmark.py

The dedicated standalone Linux workflow is configured. The full
GHXO integration workflows 49012473074, 49008947637 and 49003044127
were queued at inspection. No complete checkout or whole-file
validation, native boundary integration, external list approval,
production promotion, engine or fork changes are claimed.
