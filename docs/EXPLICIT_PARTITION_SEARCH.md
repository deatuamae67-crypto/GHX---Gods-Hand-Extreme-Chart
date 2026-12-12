# v0.140 — bounded multi-policy explicit partition search

No wire, reader or note grammar change. The optional selector grid
compares eight complete GHXO archives, with the original policy first.
The default still compares only legacy and merged. The grid varies
merge policy, raw block target (4 MiB, 256 KiB, 64 KiB), and distinct
key limit (4096, 1024, 256) in eight selected combinations; it is not
an exhaustive Cartesian product. Candidate ties favor the earlier
policy, including the legacy baseline. The grid rejects conflicting
explicit raw_target/key_limit overrides. Only the best and current
complete candidates are retained, in addition to the temporary files
used by the encoder. Each full candidate must be verified, with its
actual length, ordered-record digest, count and chart metadata
compared. Source identity is checked before publication.

    python select_explicit_partition.py source.ghx output.ghxo --version 6 --search-grid

## Actual local GHE6 measurements

All six Python codec files were reconstructed from exact repository
content obtained via the GitHub connector, and verified by Git blob
hash. This time the GHE6 benchmark uses actual repository encoders and
decoders, not the earlier local codec reproduction. The full GitHub
checkout remains unavailable due to DNS. The local six-module subset
does not include the full GHX/GHXO builder.

| Module | Git blob |
|---|---|
| explicit_id_profile_research.py | 287ef2a86e0654beb7457b272d039cba9a0bb5cc |
| layered_explicit_id_research.py | 5fc6cf91b91fa3ae5a2144f2d0ba58aaae0788e3 |
| extended_explicit_id_research.py | d386fd7e59100069cf281d6b960e1d762171a4e9 |
| compact_explicit_directory_research.py | 0a99311fefe290b0aa6a66e0ddfbf045c33e7540 |
| compact_explicit_dictionary_research.py | 4d875d118f61df5931476739ac3a8a3ab695d88e |
| compact_explicit_header_research.py | 5c3654994d4577fe242034cc077088a247993768 |

The previous 50 B GHE6 payload for 100000 identical records was
reproduced. Eight standalone tests passed (five previous partition
tests plus three new policy/actual payload tests).

Five 20000-note fixtures, source blocks of at most 1024 records,
all eight policies, fixed local ID page stride 65536, standard
GHE6 candidate generation. Actual compressed payload lengths
include dictionary, local page directory, page modes and header.
The reported framed size adds exact revision-4 block header lengths
(33 bytes + two varints). It excludes the GHX global directory,
chart metadata, GHXO index and trailer. No full archive sizes or
native integrated measurements are claimed.

| Fixture | Legacy B | Merged B | Grid B | Selected policy (zero-based) | Winning payload B | Winning headers B |
|---|---:|---:|---:|---:|---:|---:|
| identical | 1320 | 75 | 75 | 1 | 36 | 39 |
| uniform 256 | 30261 | 20526 | 20526 | 1 | 20487 | 39 |
| unique | 20296 | 9009 | 9009 | 1 | 8819 | 190 |
| sections | 1608 | 113 | 113 | 1 | 74 | 39 |
| phase | 24995 | 25015 | 19782 | 5 | 19630 | 152 |

The phase fixture contains eight sections of 2500 records each,
each sampling 128 note values. Section is part of the complete
dictionary key. Limiting the vocabulary to 256 keys gives four
blocks and reduces framed size 20.92% relative to simple merging,
20.86% relative to legacy. The grid improves on the better of
legacy and merged in one of five fixtures, ties in the other four.
The remaining policies are not claimed to be generally beneficial.
All 388 physical GHE6 payloads were decoded byte-for-byte, and
all 800000 occurrences across 40 trials verified by exact ordered
record SHA-256 and count. Single local aggregate benchmark time
26.39 s, not a speed guarantee.

The complete-file grid selector and its GHXO v6 integration
regression have been published and configured for CI, but not
executed locally. Whole-file selection uses actual candidate
lengths, not the partial framing metric of this benchmark.

Tested/published new Git blobs:
- explicit_partition_search.py 9ba548d1835630ef8dd15446136d0a0c99c39679
- explicit_partition_search_benchmark.py 512f9d822bd998968c8e3860bd072f6d24d3edd1
- tests/test_explicit_partition_search.py f22f2c5fd27508ee42e11caef5e43b3192ad37d5

Reproduce:
    python -m unittest discover -s tests -p test_explicit_partition_search.py -v
    python explicit_partition_search_benchmark.py

CI run 49012473074 and reference run 49012473090 queued at inspection.
Earlier complete-archive workflows are also queued. No production
promotion, external approval, new global compression minimum,
or engine/fork change claimed.
