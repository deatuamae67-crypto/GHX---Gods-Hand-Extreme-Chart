# v0.118 — GHE3 extended generic compression

GHE3 retains the GHE2 header, exact explicit ID grammar, dictionary,
page directory and page sizes, with magic GHE3. Modes 0..4 and
the two-layer mode encoding retain their GHE2 meanings. New modes
5 and 6 are standard Zstandard frames and Brotli streams respectively.
The encoder uses Zstandard level 19 and Brotli quality 9, lgwin 16,
generic mode. It compares raw storage, six single codecs, and up to
30 ordered pairs of distinct codecs; each accepted layer strictly
shrinks including the u32 intermediate extent field. This is a fixed
configuration search, not exhaustive tuning.

The Python prototype calls native shared libraries via ctypes, with
no added Python packages. Zstandard decoding requires standard frame
magic, exact known content size, one complete frame and exact bounded
destination size. Brotli uses the streaming decoder with a fixed
output buffer, checks success and full input/output consumption, and
does not enable the large-window extension. All output and
intermediate lengths are bounded by the existing raw component
budget (8 MiB maximum); native codec internal working memory is
additional. Missing shared libraries fail explicitly. Local Linux
was tested; Windows library discovery/deployment and native C++
integration are outstanding. GHE1 and GHE2 remain unchanged.

## Local validation

Eight unittest methods passed (six GHE1/GHE2 regressions and two
GHE3 tests) on Python 3.13.5. New tests include both native byte
codecs, truncation, trailing/concatenated input, incorrect output
length, layered decoding where beneficial, and 15 complete profile
configurations with every explicit ID compared against input.
Published Git blobs match the locally tested files:
- extended_explicit_id_research.py b19725e74500b4394124c48aa3d841819f92fccf
- tests/test_extended_explicit_id.py 9264ed8e80177de186b6bd0f7c28eeef8968b255
- extended_explicit_id_benchmark.py 3336735747501223be13aaf066236981ae56adaf

Seven 100000-note fixtures at two strides, 14 complete GHE3
payloads, 2828 verified ordinal queries. Each candidate passes
the existing exact record inverse and SHA-256. Measurements:

| Keys | Input | GHE2 4096 | GHE3 4096 | GHE2 65536 | GHE3 65536 |
|---:|---|---:|---:|---:|---:|
|1|identical|367|367|100|78|
|2|alternating|373|373|108|84|
|2|rare|499|499|242|236|
|2|uniform|12675|12675|12560|12560|
|4|cycle|452|428|125|89|
|256|uniform|100431|100380|100316|100265|
|1024|rare|2436|2211|1940|1899|

Nine comparisons improve and five tie. Brotli is selected for
the highly redundant large pages. New layered modes also win
in dictionaries or pages (including mode 38, Brotli then raw
DEFLATE; mode 67, bzip2 then LZMA2; mode 83, bzip2 then
Zstandard). No global compression optimality claim.
Best GHE3 payload 78 bytes, 0.00624 bits/note, for 100000
identical notes at stride 65536. The original packed ID bytes
remain 12500. All sizes exclude the outer archive framing.
The logical explicit-ID guarantee applies before general byte
compression, not to physically separate bit intervals afterwards.
No external leaderboard eligibility assertion.

Reproduce on Linux with libzstd1 and libbrotli1 installed:
    python -m unittest discover -s tests -p test_extended_explicit_id.py -v
    PYTHONPATH=tests python extended_explicit_id_benchmark.py

GHE3 remains experimental; no new registered production codec
or engine changes. Linux CI configured in extended-explicit-id.yml.
Prior GHE1/GHE2 and tag-53 native/integration gates were queued
at inspection. Full archive accounting and cross-platform native
reader validation remain outstanding.
