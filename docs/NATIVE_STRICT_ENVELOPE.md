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
