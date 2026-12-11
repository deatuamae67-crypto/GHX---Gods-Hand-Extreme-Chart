# v0.97 — native indexed entropy research

Opt-in C++17 IndexedEntropyView supports the stored entropy bodies
and checkpoint grammar of experimental tags 43 and 44. It owns
one bounded compressed payload and returns an immutable string_view
of the exact note bytes, plus its section ordinal. No production
dispatch or GHXO file-level reader changes.

The parser checks model, dictionary, stride, bit widths, packed
padding, column mode and bounds. It supports the four adaptive
column modes and fixed-width tag-43 points. Full verification
streams SHA-256 over the exact reconstructed record headers and
note bytes, checks all checkpoints against the sequential entropy
state, checks canonical symbol usage, model normalization, exact
raw extent and terminal state. It never allocates a decoded note
array or materializes a complete expanded block. It requires the
expected raw digest from a verified enclosing block header; this is
not authentication of an untrusted archive by itself.

After verification, record_at locates the checkpoint by integer
arithmetic and executes at most stride rANS transitions. It
returns a view of the dictionary bytes with lifetime limited to
the reader. Opening and verification remain linear. The payload
is owned in RAM, not memory-mapped. No native global GHO2/GHXO
integration or zero-I/O-latency guarantee.

Build the optional test executable:
    cmake -S native -B build/native -DGHX_INDEXED_ENTROPY_RESEARCH=ON
    cmake --build build/native --target ghx-indexed-entropy-research-test
    PYTHONPATH=. python tests/native_indexed_entropy_research.py build/native/ghx-indexed-entropy-research-test 6000

The Linux gate uses Python-generated candidates for both tags,
all supported strides, four synthetic distributions, and 6000
and 100000 notes. It checks exact bytes at random and boundary
ordinals, rejects unverified queries, invalid ordinals, invalid
digests and malformed payloads. CLI elapsed time includes startup,
file reading, full verification and query output; not an isolated
native lookup benchmark. CI pending. No measured native speedup
or production promotion. Codec-40 promotion, GHO2, GHXO v1 and
GHXO v2 gates were queued at inspection. No engine changes.
