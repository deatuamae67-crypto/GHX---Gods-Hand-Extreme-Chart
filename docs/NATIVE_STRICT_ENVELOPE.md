# Native GHXS v10 envelope: first component

Experimental component only. The C++ inverse reconstructs the exact v10 syntax tokens, expands the v8 key table, enforces both canonical representations, and rebuilds the compact GHE6 frame header with bounded canonical varints. It checks sizes before allocation/appending; metadata expansion has a caller budget. Legacy 54/55 frames pass through unchanged, exactly as in the Python envelope layer. The frame payload remains filtered and unverified. Do not treat successful envelope decoding as transport admission.

The full outer compression reader, SHA-256 binding, projection framing, paired dictionary/decimal transforms, Gray/ID plane inverses, and independent source record verification still need to be wired together in native code. No new GHX wire format or change to the Python verifier.

The differential gate compares syntax precedence, UTF-8 escapes, budget violations, all five frame strides, dictionary and page extent flags, dense paired flags, malformed canonical varints, and seeded random inputs to the Python reference. Run:

```sh
cmake -S native -B build/native -DGHX_STRICT_ENVELOPE_RESEARCH=ON
cmake --build build/native --target ghx-strict-envelope-test
PYTHONPATH=. python tests/native_strict_envelope.py build/native/ghx-strict-envelope-test
```

The Apple encoder compatibility change separately preserves the exact token-rendering gate on all platforms. CI results pending.

Temporary CI policy (2026-12-16): the prior native envelope conformance run succeeded on both macOS ARM64 and Linux. Automatic runs now target Linux only; macOS remains available through the manual `apple` input. This avoids Apple runner disruption affecting ongoing work, without removing the portable source path. Existing Windows/Linux workflows remain unchanged.

## Follow-up to PR #7 review

The syntax canonicality check uses a bounded byte trie, preserving the first-matching-alternative precedence of the Python regex. Ordinary bytes no longer scan the syntax table. The differential driver distinguishes caught validation errors (exit 1, diagnostic on stderr, no stdout) from unexpected exceptions and output failures (exit 2); crashes and partial output fail the gate. Added overlapping-token and 8 MiB metadata cases and explicit workflow path filters for reference helpers. No wire-format change. New CI results pending.

## Follow-up to PR #8 review

All root Python modules now trigger the differential workflow, avoiding gaps in transitive imports. The driver parses decimal limits against its 64 MiB bound before multiplication, treats oversized and invalid limits as normal input rejections, and ignores SIGPIPE where available so output failures return status 2. Input I/O failures also return status 2. Added oversized-limit and POSIX closed-pipe regression checks. CI pending.

## Native v10 transport header

The next native component parses the exact 38-byte v10 header, including stride, ranking, paired/layered projection and outer codec mode. All 256 flag combinations and malformed header lengths/magic are covered by a reference-derived test. The 32-byte body binding is returned verbatim, not authenticated. Outer decompression and SHA-256 verification remain separate unfinished steps.
