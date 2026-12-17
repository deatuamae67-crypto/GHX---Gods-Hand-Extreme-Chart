# Native GHXS v10 transport and envelope

## Transport integrity

`parse_v10_transport_header` parses the exact 38-byte header and returns the binding as opaque bytes. The differential tests cover all 256 flag values, stride, ranking, pairing, layering, outer codec, malformed lengths and magic.

`read_v10_transport(source, max_input_bytes, max_body_bytes, consume)` reads one binary stream through EOF, including non-seekable input. It accepts a single checksummed Zstandard frame with known size, no dictionary ID and at most a 128 MiB window, or a length-prefixed raw DEFLATE, raw LZMA2 or Brotli stream. Alternate outer codecs and the optional intermediate Zstandard frame have a 1 MiB decoded-outer limit. The caller's body limit also applies to the intermediate frame. The final projected body has its own check against the caller's body limit.

The reader stages up to `max_body_bytes` of projected data in a temporary file. It checks all extents and compares `SHA256(header[0:6] || SHA256(projected_body))` with the stored digest before invoking the callback. Allow temporary disk space for the projection. Callback views expire on return. A callback or I/O error during replay can interrupt delivery. This unkeyed digest checks integrity only. It cannot certify provenance or validate a chart.

The test compares exact projected bytes across all four codecs in single and layered configurations. It also checks real v10 files whose original notes were independently verified in Python. Truncation, trailing bytes, over-budget data and a valid recompressed stream with a mismatched digest must produce no output.

## Envelope helpers

The C++ inverse reconstructs the exact v10 syntax tokens, expands the v8 key table, enforces both canonical representations, and rebuilds the compact GHE6 frame header with bounded canonical varints. It checks sizes before allocation and applies a caller budget to metadata expansion. Legacy 54/55 frames pass through unchanged, as in Python.

## Projected metadata and blocks

`read_v10_projection` reuses the integrity-checked temporary file. It expands metadata tokens, validates a JSON object with unique keys, reads canonical unsigned integers and checks the declared row and frame counts. The caller caps compressed input, projected body, metadata bytes, JSON nodes, notes and frames. Frame sizes have a separate format bound. Every frame except the last carries a length. The final frame consumes the remaining bytes.

The first pass checks every frame header, tag, row total, dictionary and ID
stream. It keeps only one frame at a time. A faulty final page prevents
all callbacks. A second pass supplies the first ordinal, raw byte count,
dense flag and expanded frame to the visitor. The filtered view expires
when the callback returns. I/O errors or visitor exceptions can interrupt
replay.

### GHE6 occurrence identifiers

`frame.ids.packed` contains one positive-width ID per row in little-endian
bit order. The reader checks interior page offsets, widths, padding and
coverage of every key. Literal pages use inverse Gray coding when marked
dense and an inverse bit-plane permutation for groups of eight rows. The
final zero to seven rows retain their original bit layout. Internally
compressed streams use the existing bounded GHE6 page decoders. No ID is
inferred from a run length. An ID can occur many times, each time in its
own slot.

The packed slot transcript retains dictionary ranks when `frame.ids.ranked`
is set. The separate `frame.records` view contains the restored records in
original order, including for GHE4 and GHE5. Each record starts with two
little-endian 32-bit integers (section and byte length), then the original
JSON note bytes. The view expires at the end of the callback.

### Native chart admission

Use `read_v10_chart` for chart input. It validates the section skeleton,
section ordering across frames and the presence of the target note arrays.
`read_v10_projection` also accepts synthetic metadata objects for tests.
Both APIs check every dictionary, ID and note before the first callback.
They reverse ordinary and decimal columns, layered prediction, dense suffixes
and stable ranking. In mode zero the dictionary length describes the
unfiltered bytes. Enforce it after restoring the columns. For other modes
the stored length applies directly. The first pass hashes the actual
ordered records. Compare the returned 32-byte `ordered_sha256` with an
independent source digest to establish identity. A successful decode
does not establish authorship or record-list eligibility.

Set `record_bytes` independently of wire, projection, metadata and note
limits to cap the total size of the restored records. The default is
128 MiB. A public visitor decodes at most twice this byte budget across
validation and replay. Cache generation decodes once into a private
temporary file bounded by the output budget. It copies that file to the
caller only after the final manifest passes. A destination I/O error can
still interrupt that copy. Allow disk space for the projected body and
cache during validation and two copies of the cache during delivery.
Frame working buffers include decoded IDs, dictionary data and up
to 8 MiB of records per block. No full chart array is required.
`restore_v10_ghx` writes a private, bounded revision-1 gameplay cache
using stored or Zstandard blocks. It retains one offset per block. The
manifest including offsets must fit the metadata budget. Always discard
partial output on write failure or resource exhaustion. This cache is a
derived ordinary archive and cannot replace the original strict evidence.

The differential gate compares the native records, digest and reopened
cache with the original Python source across twelve v10 combinations.
It includes duplicate notes, reordered keys, negative times, whitespace,
decimal spellings, long fractions and paired fields. Tests also cover all
ID widths and strides, wrong limits and SHA-bound corruption in the last
frame. The wire format is unchanged.

## Running both tests

The differential gate compares syntax precedence, UTF-8 escapes, budget violations, all five frame strides, dictionary and page extent flags, dense paired flags, malformed canonical varints, and seeded random inputs to the Python reference. Install the standard native build dependencies, Brotli development libraries and the Python codec requirements first.

```sh
cmake -S native -B build/native -DGHX_STRICT_ENVELOPE_RESEARCH=ON -DGHX_STRICT_TRANSPORT_RESEARCH=ON
cmake --build build/native --target ghx-strict-envelope-test ghx-strict-transport-test
PYTHONPATH=. python tests/native_strict_envelope.py build/native/ghx-strict-envelope-test
PYTHONPATH=. python tests/native_strict_transport.py build/native/ghx-strict-transport-test
```

The Apple encoder compatibility change separately preserves the exact token-rendering gate on all platforms.

Temporary CI policy (2026-12-16): the prior native envelope conformance run succeeded on both macOS ARM64 and Linux. Automatic runs now target Linux only; macOS remains available through the manual `apple` input. This avoids Apple runner disruption affecting ongoing work, without removing the portable source path. Existing Windows/Linux workflows remain unchanged.

## Follow-up to PR #7 review

The syntax canonicality check uses a bounded byte trie, preserving the first-matching-alternative precedence of the Python regex. Ordinary bytes no longer scan the syntax table. The differential driver distinguishes caught validation errors (exit 1, diagnostic on stderr, no stdout) from unexpected exceptions and output failures (exit 2); crashes and partial output fail the gate. Added overlapping-token and 8 MiB metadata cases and explicit workflow path filters for reference helpers. No wire-format change.

## Follow-up to PR #8 review

All root Python modules now trigger the differential workflow, avoiding gaps in transitive imports. The driver parses decimal limits against its 64 MiB bound before multiplication, treats oversized and invalid limits as normal input rejections, and ignores SIGPIPE where available so output failures return status 2. Input I/O failures also return status 2. Added oversized-limit and POSIX closed-pipe regression checks.
