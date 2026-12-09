# GHX — God's Hand Extreme Chart

Experimental standalone lossless FNF chart container for [God's Hand of Principality and Demise](https://github.com/deatuamae67-crypto/Gods-Hand-of-Principality-And-Demise).

**Every note exists. Every note counts once. Every note is preserved.**

GHX1 v0.2 preserves one explicit serialized note record per original note, including identical duplicates and ordering. Generic compression exploits byte redundancy. The chart schema contains no note multipliers, count-as-N notes, or procedural generators. GHX is not yet a format approved by any record list.

## Quick start (Python 3.10+; no third-party packages)

```sh
python ghx.py pack song.json song.ghx --profile absolute
python ghx.py inspect song.ghx
python ghx.py verify song.ghx --against song.json
python validate_ghx.py song.ghx
python ghx.py unpack song.ghx restored.json
python benchmark.py song.json
python -m unittest discover -s tests -v
```

The verify, unpack, independent validator and benchmark commands have a default validation budget of 10 million decoded notes; adjust `--max-notes` to an appropriate explicit budget for your own trusted chart. Inspect checks the manifest, not the actual records.

Profiles:

| Profile | Candidates |
|---|---|
| `fast` | Original stored/DEFLATE |
| `legacy-max` | Original v0.1 max: stored, DEFLATE, bzip2, XZ/LZMA2 |
| `balanced` | Stored, DEFLATE, bzip2, including predictive columns |
| `max` | All original and predictive-column codecs |
| `absolute` | Max plus additional DEFLATE strategies, bzip2 levels and XZ settings |

Per block the encoder retains the smallest complete payload, including filter framing. At identical block boundaries max cannot exceed legacy-max in payload size and absolute cannot exceed max. Use `--block-size` to choose a raw target up to 8388608 bytes. v0.2 readers open v0.1 files; v0.1 readers cannot open the new codec IDs (use legacy-max for compatibility). No claim is made that GHX always beats THR or achieves a mathematical compression optimum.

## Implemented

- Psych JSON streaming import and export, without a full in-memory note array.
- Explicit ordered records, exact JSON decimal values, metadata and note fields.
- Independently compressed blocks with offsets and SHA-256 integrity checks.
- Adaptive per-block lossless codecs and bounded block decompression.
- Five reversible columns: section, timestamp, lane, sustain, and remaining JSON fields.
- Exact decimal coefficient prediction (timestamp delta-of-delta, lane delta, direct sustain); literal fallback for exceptional numeric spellings.
- No run-length or note multiplicity operation in the chart representation.
- Absolute compression search and legacy-max baseline.
- Reference verification against a source JSON.
- Separate structural validator that counts actual decoded records rather than trusting header counts.
- Round-trip and corruption tests; Windows/Linux CI workflow.
- Benchmark CLI with measured byte counts, bits per note and timings.

See [GHX1 format specification](docs/GHX1.md). JSON whitespace and number spellings may change; the chart's values and ordered note records are preserved.

## Roadmap

1. Expand real-chart testing and compare with THR/GHB/GHC/GHN.
2. Add further reversible transforms and specialized entropy codecs (license review first).
3. Native C++ streaming decoder, timestamp index, and Gods Hand integration.
4. THR/FLP/FSC/MIDI direct import, incremental writer/editor, and stronger resource budgeting.
5. Formal interoperability and independent record-list review.

This reference implementation is experimental. Block offsets enable selective block decoding, not yet temporal seeking. Physical offsets and section fields are finite. The manifest is held in memory; no claim of petabyte-scale validation or arbitrary-precision indexing is made. Do not treat file integrity checks as proof of authenticity or record eligibility.

### Reproducible benchmarks

`python benchmark.py song.json --profiles legacy-max max absolute` compares the original and new profiles on the same input. `python bench_synthetic.py --notes 20000` produces three small synthetic fixtures (regular, dense, irregular) with explicit individual notes; these are not record-list charts. Both scripts validate equivalence before reporting measured sizes.
