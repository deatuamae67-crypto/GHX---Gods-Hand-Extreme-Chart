# Codec 26 — shared preset rANS models (v0.27)

The aim is to avoid repeated frequency-table overhead without creating
dependencies on earlier blocks. All 27 codec IDs and existing container
revisions remain independent of other note blocks. Codec 26 uses the
compact binary directory of codec 24 and adds local subcodec 26. The
new local ID is permitted only at the outer five-column directory,
not within nested entropy planes or earlier codecs.

## Wire model bank

Eight immutable tables are part of the codec definition. All 256 byte
symbols have baseline frequency 1. Add the following values to that
baseline (ranges inclusive):

| Model | Additional frequencies |
|---|---|
| 0 | 15 to every symbol |
| 1 | 1920 to symbols 0..1 |
| 2 | 960 to symbols 0..3 |
| 3 | 240 to symbols 0..15 |
| 4 | 60 to symbols 0..63 |
| 5 | 120 to symbols 0..15 and 128..143 |
| 6 | 3072 to symbol 0, plus 48 to each symbol 0..15 |
| 7 | 40 to symbols 32..127 |

Each table sums to 4096. Cumulative starts are the sums of frequencies
of smaller byte symbols. Each stored local stream consists of one byte
model ID (0..7), four little-endian bytes of rANS initial state and the
renormalization byte stream. The rANS recurrence, state interval and
termination rules are identical to codec 9, except the table is obtained
from the selected preset rather than stored in the payload. Every byte
of the declared expanded stream is decoded individually. Require exact
stream consumption and final state 2^23. The initial state is in
[2^23,2^31). Expanded and stored lengths are validated by the surrounding
directory. All earlier numeric inverses and block hashes still apply.

No model contains a note, timestamp sequence, whole-record dictionary or
repeat instruction. Even highly repetitive data decodes to explicit
individual field symbols and records. There is no state shared at runtime
between blocks. Models are not trained on the current archive.

## Search

Absolute retains the v0.26 candidates, including codec 25. For the six
binary directory families, it also compares a codec 26 variant. Ordinary
stored column streams (local IDs 0,1,2,3,7,9,12,13) can be decoded and
re-encoded using a preset without rerunning the numerical transform.
Local context and raw LZMA2 streams are retained as-is. The current
encoder searches streams of up to 262144 decoded bytes, skips streams
already at most five bytes, ranks the eight models by estimated
zero-order bit cost, then encodes the two best-ranked models and selects
a strictly smaller stored stream when available. Floating-point scores
are encoder heuristics only; the wire frequencies and decoder arithmetic
are exact integers. The complete candidate competes with the prior
payloads and must reconstruct the original record bytes. Use
v26-absolute to exclude the new ID. This is not a theoretical optimum.

## Validation

    python -m unittest discover -s tests -p test_preset.py -v
    python preset_benchmark.py --notes 800
    python preset_benchmark.py --notes 800 --native build/native/ghx-native

The benchmark distinguishes individual byte-stream savings against
dynamic rANS from actual whole-file savings against all previous GHX
codecs. Synthetic fixtures use 8192-byte block targets to exercise
short column streams. Do not equate these measurements with large-chart
or THR superiority. The current fixed model bank is a first step towards
reusable statistical models; archive-trained model banks and their
amortized cost and random-access contract remain future work.
