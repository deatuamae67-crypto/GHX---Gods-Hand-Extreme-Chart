# Compact raw LZMA2 — codecs 21 and 22 (v0.22)

The objective is smaller complete lossless GHX archives, not merely smaller
compressed payloads. Raw LZMA2 removes the XZ stream header, block headers,
checksums, index, footer and padding. GHX retains its existing block sizes,
record counts, SHA-256 integrity checks and per-note semantics. XZ remains an
eligible candidate. No whole-note aliases or count-as-N representations are
introduced.

## Raw stream and dictionary

Use one complete raw LZMA2 stream (liblzma LZMA_FILTER_LZMA2 /
Python FORMAT_RAW and FILTER_LZMA2). No XZ or LZMA-alone wrapper. The
dictionary size is the smallest power of two greater than or equal to
the declared expanded byte count, with a minimum of 4096 bytes:

    D = max(4096, next_power_of_two(decoded_size))

The declared size must be 1..8 MiB, so D is at most 8 MiB.
LZMA2's internal properties and chunks carry their ordinary format
semantics. No external dictionary, preset dictionary or filter chain
is permitted. Exactly one stream must terminate with the required end
marker, consume all stored bytes and reproduce exactly the declared
expanded length. The decoder bounds the output to declared size + 1
and rejects truncation, additional streams, trailing bytes, malformed
properties and incorrect decoded sizes. The existing GHX SHA-256 checks
decoded record bytes. This is not a bound on total process memory.

## Wire layout

Block codec 21:
- u8 mode 0: immediately followed by raw LZMA2 for the original record
  stream, with decoded size obtained from the existing BLK1 header.
- u8 mode 1: little-endian u32 expanded filtered length (24..8 MiB),
  followed by raw LZMA2 for the codec 4–6 predictive column representation.
  Restore the columns to the exact original block bytes.
- Other modes are rejected.

Block codec 22:
- Identical binary directory and numeric modes 0..3 to codec 20.
- Local subcodec 21 is now additionally permitted in the five-column
  directory and mode-3 residual plane entries.
- Local subcodec 21 is the bare raw LZMA2 stream described above, with
  expanded size from the existing entry (or plane row count/bit width).
  It has no mode byte or separate filtered length. It cannot recurse.
- Local subcodec 20 keeps its codec 20 higher-order context meaning.
- Earlier directories do not accept local subcodec 21.

All previous wire IDs remain unchanged; no new GHX container revision is
needed. The encoder must preserve every individual note, including exact
duplicates, arbitrary supported decimal values, order and extra fields.

## Search

Absolute retains the v0.21 candidate set. Raw LZMA2 is tried at presets
3, 6, and 6 extreme, with the same derived dictionary. Only the smallest
complete encoded candidate wins. Codec 21 mode framing and codec 22
directory sizes count toward the comparison. Individual stream choices
are heuristic; no exhaustive mathematical optimum is claimed. Existing
block and layout optimizers are unchanged. The search incurs additional
CPU and compressor memory overhead.

Use v21-absolute to restrict the search to codec IDs 0..20.
Use v20-absolute for IDs 0..19. These profiles freeze the earlier
encoder candidate sets, not identical cross-platform compressed bytes.
Native and Python may differ in their search heuristics.

## Tests

```sh
python -m unittest discover -s tests -p test_raw_lzma.py -v
python raw_lzma_benchmark.py --notes 2000
python raw_lzma_benchmark.py --notes 2000 --native build/native/ghx-native
```

The benchmark uses five synthetic explicit-note distributions (regular,
dense, typed, irregular and exact binary floating-point values). It
compares complete non-indexed archives with equivalent chart metadata,
including supported THR DEFLATE, LZMA and Zstandard representations.
Every exported THR is read back and checked against the GHX record
sequence and chart metadata. This is not a real-chart corpus or a
guarantee that GHX always beats THR. Results are reported by CI, not
estimated. Engine integration and external list review remain deferred.
