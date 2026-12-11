# v0.86 — direct binary-symbol entropy research

Tag 40 is hypothetical; production GHX readers do not accept it.
This experiment tests a direct entropy representation, not a rule
that creates a number of identical notes. A block is eligible only
when it contains exactly two distinct complete section+note keys.
Each original record is consumed individually and in order when
training and making the source ID stream; the rANS encoder processes
each symbol once in reverse order. Both inverses emit exactly one
original record per symbol in forward order. No repeat instructions,
zero-width singleton model, procedural generation or multiplicity.
Other blocks retain existing production codecs. External record-list
eligibility is not established.

## Wire experiment

Outer frame <BI> contains generic byte codec and decoded body size.
The body starts with <BBIHH>: precision (12 or 16), context (0 or 1),
row count, frequency of symbol zero for previous symbol zero and one.
Context zero uses one frequency for both; context one uses the previous
decoded symbol and starts at context zero. Frequencies are rounded
empirical counts, clamped to 1..2^precision-1. Thus both symbols are
possible in every model. An unused context uses a balanced frequency.
Two distinct keys follow, each u32 length then exact u32 section plus
note bytes, in first-use order. The remaining stream is a u32
little-endian rANS state and byte-renormalization stream. Initial
encoder state L = 2^23; decoder must finish at L and consume every
byte. Canonical first-use order and model frequencies are checked.
Outer candidates: stored, DEFLATE, bzip2 and raw LZMA2, retaining only
shrinking nonstored layers. All encoded and decoded sizes bounded by
8 MiB and individual notes by 1 MiB. No recursive envelopes.

Two separately implemented state walks verify exact reconstructed
bytes. They share the generic byte codec library and framing limits;
full archive SHA-256 and ordered record identity remain required.

## Metrics and validation

The benchmark reports the actual rANS stream, the entire entropy
body (dictionary and model included), and stored frame cost **before**
generic byte compression; it reports whole-chart rates only if all
notes are covered by eligible blocks. Native Absolute is compared
with complete hypothetical revision-4/grouped-revision-4 byte counts,
including indexes and footer. All prior physical candidates remain
available; no new archive is published. Fixtures: skewed and uniform
binary, alternating binary, and one rare distinct record in a block.
The last is synthetic, not a general compression guarantee. Tests
exercise both precisions and contexts, exact ordered bytes, malformed
frames, singleton rejection and a sub-bit body. CI pending.

Cached fixed-width ID lookup from v0.84 remains a separate access
path. This sequential rANS stream cannot provide direct arbitrary
ordinal access without checkpoints or decoding a bounded page.
Future research must compare complete index costs and cold/cached
access latency before integrating an entropy page format. No engine
or production-format changes.

## v0.88 — native C++ interoperability gate

An opt-in C++17 research implementation now encodes and decodes the
same tag-40 payload grammar, reusing native generic byte codecs
0/1/2/21. It tests the two precisions, both contexts and shrinking
outer layers, and verifies its selected payload by exact inverse.
It is built only by explicitly enabling GHX_BINARY_ENTROPY_RESEARCH;
the production library's dispatch, writers, readers, archive
revision, resume format and default build remain unchanged.

```sh
cmake -S native -B build/native -DGHX_BINARY_ENTROPY_RESEARCH=ON -DCMAKE_BUILD_TYPE=Release
cmake --build build/native --target ghx-binary-entropy-research-test
PYTHONPATH=. python tests/native_binary_entropy_research.py build/native/ghx-binary-entropy-research-test
```

The cross-language test compares all Python candidates with C++
decoding and the best C++ candidate against both Python inverses,
with malformed payload and ineligible-alphabet cases. It reports
payload bytes and CLI elapsed time including file I/O and process
startup. CI pending; no claim of native speedup or production
promotion. A production integration needs independent validation
dispatch, all writer/resume allowlists, packaging, security and
cross-platform archive conformance. Global ordinal access remains
outstanding. The v0.87 focused tests passed on Ubuntu at inspection;
its whole-file benchmarks were still running.

## v0.89 promotion branch

The v0.88 opt-in C++ gate 48861398906 passed. Five tested native payload sizes equal Python best (64, 67, 168, 1316 and 66 bytes respectively). The production candidate is isolated on research/codec40-production-gate: normal C++ library linkage, production Python codec and separate independent validator, Absolute strict-smaller selection, resume allowlists, package modules and differential mutation seed. The dedicated gate tests physical GHX files, native and Python packing, ordered digest and interrupted/resumed native pack, Linux package imports and differential mutations, Windows conformance. Pending CI; no main promotion. Historical profile behavior is retained. The generic byte codec and rANS state semantics are unchanged.
