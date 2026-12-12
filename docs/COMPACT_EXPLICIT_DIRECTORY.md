# v0.119 — GHE4 packed explicit-page directory

GHE4 preserves the GHE3 28-byte header layout, dictionary and page
components byte for byte, changing only magic and directory layout.
For P pages and S stored page bytes, the original directory takes
4*(P+1) bytes. GHE4 stores P-1 interior offsets with width
w=max(1,bit_length(S-1)). First offset zero and final offset S are
implicit in the frame, not additional bytes. Packed values are
little-endian with zero high padding. Exact directory size is
ceil((P-1)*w/8), including zero bytes for one page. Since S is
bounded by 8 MiB, w<=23 and each individual interior offset needs
at most four source bytes. No directory decompression is required.
The reader validates exact frame extent, padding, strictly increasing
offsets and every page extent before verification. Both dictionary
and page bytes are unchanged, as are all note IDs, page stride,
generic byte codec and expansion bounds. No new note generation
or multiplicity instruction. Warm lookup remains arithmetic;
full verification remains linear. GHE1..3 retain their existing
wire layouts through default directory hooks.

## Actual local validation

11 unittest methods passed (8 regressions and 3 new methods) on
Python 3.13.5 Linux. No skipped methods in that run. Tests cover
15 complete new fixture/stride combinations, all explicit IDs
in each page, component byte identity, one-page empty directory,
offset widths crossing byte boundaries, invalid padding/extent,
digest rejection and selective reads. Optional shared-library
tests now report a skip if the dependencies cannot be loaded
in a general reference environment; the dedicated GHE3/GHE4
benchmark still requires the libraries and fails if missing.

Exact tested/published Git blobs:
- explicit_id_profile_research.py 3968f74dcdfc277533581b7d008cdd77e50855c7
- compact_explicit_directory_research.py 9aad5c43edcc5d9fdee4a4108df6c65c398c3cc9
- tests/test_compact_explicit_directory.py 3d134794053f6b2736b5ba8c62cf0207f8599f24
- compact_explicit_directory_benchmark.py 902d392bbc7abab30d097cd7e252e16e75443b5d
- tests/test_extended_explicit_id.py 88dfff02aa4e407497fa16ef2c4d0196c4049ca8

21 paired complete payload measurements, 100000 notes each,
4242 random/boundary ordinal queries, full exact inverse and source
SHA-256. All pairs use identical compressed dictionary and page
bytes. Complete payload sizes:

| Keys | Input | GHE3 256 | GHE4 256 | GHE3 4096 | GHE4 4096 | GHE3 65536 | GHE4 65536 |
|---:|---|---:|---:|---:|---:|---:|---:|
|1|identical|3954|2971|367|287|78|67|
|2|alternating|4351|3368|373|293|84|73|
|2|rare|4087|3104|499|422|236|225|
|2|uniform|14505|13620|12675|12613|12560|12550|
|4|cycle|4356|3373|428|351|89|78|
|256|uniform|102196|101457|100380|100327|100265|100256|
|1024|rare|6628|5694|2211|2140|1899|1889|

All 21 pairs improve. Largest absolute saving 983 bytes, largest
relative saving 24.86% (3954 to 2971 B). In the identical fixture
at stride 65536, the directory shrinks from 12 to 1 byte and total
payload from 78 to 67 B, or 0.00536 bits/note. Packed logical ID
sequence remains 12500 bytes. These are synthetic payloads excluding
outer GHX framing. No record-list eligibility, global optimality,
universal rate or native integration claimed.

Prior tag-53 native indexed 48971064572, native ordinal 48971068806,
integrated 48971072364 and GHE3 Linux 48973495543 passed. Earlier
GHE1/GHE2 platform workflows still queued at inspection. GHE4
dedicated Linux CI newly configured. No Windows native library
deployment test, no production registration, no engine changes.

Reproduce:
    python -m unittest discover -s tests -p test_compact_explicit_directory.py -v
    PYTHONPATH=tests python compact_explicit_directory_benchmark.py
