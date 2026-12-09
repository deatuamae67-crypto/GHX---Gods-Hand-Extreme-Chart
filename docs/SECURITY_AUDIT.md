# Security and robustness audit (v0.43)

Initial defensive audit, not a security certification. The decoder entry
points in Python and the independent validators now enforce nonempty
stored input and bounded positive decoded size before dispatching to any
codec. Codec 27 also checks its model bank at the entry point.

The deterministic harness forces every production codec (0–27, 30) on
explicit synthetic note records, including duplicates and lexical numeric
exceptions. The trained codec uses a valid fixed uniform model bank.
It compares independent Python/reference outcomes under seeded mutations,
truncation, suffixes, invalid expanded sizes and random data. A mutated
codec payload can be legal; success is not by itself a vulnerability.
Any acceptance/output discrepancy is reported and fails the test.

Archive-level tests create real revisions 1–8, mutate the serialized
bytes and independently reseal intentionally invalid root values with
valid outer SHA-256. Three readers compare acceptance: Python reference,
independent validator and native executable. Grouped sidecar and embedded
hierarchy corruption are included. No untrusted index is treated as
authenticated by a hash alone. Synthetic fixtures contain no private data.

The opt-in Clang build instruments native code with AddressSanitizer,
UndefinedBehaviorSanitizer and libFuzzer coverage. The in-process codec
target restricts fuzz-case expanded sizes to 64 KiB to bound CPU and
uses a uniform valid bank for codec 27. It catches only ordinary native
runtime errors; sanitizer findings and crashes must fail CI. The CI
campaign uses 25,000 executions with a fixed seed, per-case timeout and
RSS limit. The deterministic archive checks run as sanitizer-instrumented
subprocesses. Fuzzer corpus/reproducers are uploaded for diagnosis.

    cmake -S native -B build/fuzz -G Ninja -DCMAKE_CXX_COMPILER=clang++ -DGHX_FUZZ=ON
    cmake --build build/fuzz
    PYTHONPATH=. python tests/security_fuzz.py --native build/fuzz/ghx-native --encoder build/fuzz/ghx-encoder-test --corpus fuzz-corpus
    build/fuzz/ghx-fuzz-codec fuzz-corpus -seed=47485843 -runs=25000 -timeout=10 -rss_limit_mb=2048

Limitations: a fixed mutation campaign is not exhaustive; input data
outside the small fuzz envelope, third-party library internals, Windows
sanitizer coverage, long-running resource exhaustion, archive parser
coverage-guided fuzzing and arbitrary model banks remain further work.
External record acceptance and engine integration remain out of scope.

## v0.44 — model banks and containers

The native codec 27 entry point now validates every frequency of all five
rows even if the payload selects no rANS columns. This aligns the public
API with Python and the independent decoder. Two additional libFuzzer
targets consume explicit banks or whole containers. The bank format is
u32 expanded length, five 256-entry u16 rows, then codec 27 payload;
the harness rejects successful decoding with any invalid bank. The
container selector covers GHX, GHXH, GHX/GHXI pairs and GHX with recomputed
root SHA-256 (when the footer extent is valid). The latter permits deeper
parser coverage without bypassing production integrity checks. Only the
full validation paths are exercised, never trust an unverified index.
Both campaigns request 25,000 executions with bounded input and RSS.
Synthetic seeds cover all eight revisions, valid and malformed model
banks, and indexed hierarchy envelopes. Deterministic resource tests
cover excessive expansion, root budget, malformed JSON and recursion.
These are bounded tests, not proof of safe behavior for arbitrarily large
adversarial inputs. The previous fuzz campaign is still pending.

## v0.44 — first sanitizer finding and expanded coverage

The initial campaign's deterministic decoder phase completed, but the first valid archive exposed UBSan in RapidJSON 1.1.0 `internal/stack.h`: pointer arithmetic on the null lazy stack. GHX now copies the system include tree into the build directory when the affected expression exists and changes the capacity test to guarded integer arithmetic; empty-stack size/capacity return zero. No sanitizer suppression is used. The rerun must confirm resolution.

Native model-bank entry validation rejects invalid frequencies and sums even for unused columns. A separate bank fuzzer accepts explicit 1280 uint16 frequencies, with deterministic seeds for 12 valid and 48 invalid banks. The container fuzzer covers ordinary GHX, resealed root checksums, GHXI pairs and GHXH envelopes. The workflow adds 10,000 executions per new target, retaining 25,000 codec runs. Resource tests check bounded DEFLATE/BZIP2/XZ expansion. Archive cases are limited to 128 KiB and 4096 notes; this is not exhaustive resource-exhaustion certification.

## v0.44 — direct three-way comparison and lexical parsers

The deterministic codec mutations now exercise native decoding in a bounded binary batch, comparing exact success bytes and rejection with both Python implementations, including codec 27 with the same uniform bank. Actual discrepant payloads are saved to the corpus. A separate coverage-guided JSON target bypasses container hashes and exercises note validation and edit-plan parsing directly, including exact decimal tokens, UTF-8/escape boundaries, depth, duplicate keys and uint64/uint32 ordinal limits. It requests 25,000 additional runs. Native sanitizer failures are not suppressed; the completed runs must be inspected before claiming validation.

## Recorded result — commit b590d7d

[Security workflow 48379608014](https://github.com/deatuamae67-crypto/GHX---Gods-Hand-Extreme-Chart/actions/runs/48379608014) completed successfully. 1,073 deterministic codec cases across all 29 official IDs agreed in all three decoders. 229 archive cases covered revisions 1–8; 12 valid banks, 48 invalid banks and nine expansion-boundary cases passed. The four instrumented campaigns completed 25,000 codec, 10,000 bank, 10,000 archive/hierarchy and 25,000 lexical JSON/edit-parser executions (70,000 total), without a reported sanitizer failure in that run. These figures are bounded empirical evidence, not exhaustive proof.
