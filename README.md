# GHX — God's Hand Extreme Chart

Experimental standalone lossless FNF chart container for [God's Hand of Principality and Demise](https://github.com/deatuamae67-crypto/Gods-Hand-of-Principality-And-Demise).

**Every note exists. Every note counts once. Every note is preserved.**

GHX1 v0.1 preserves one explicit serialized note record per original note, including identical duplicates and ordering. Generic compression exploits byte redundancy. The chart schema contains no note multipliers, count-as-N notes, or procedural generators. GHX is not yet a format approved by any record list.

## Quick start (Python 3.10+; no third-party packages)

```sh
python ghx.py pack song.json song.ghx --profile max
python ghx.py inspect song.ghx
python ghx.py verify song.ghx --against song.json
python validate_ghx.py song.ghx
python ghx.py unpack song.ghx restored.json
python benchmark.py song.json
python -m unittest discover -s tests -v
```

The verify, unpack, independent validator and benchmark commands have a default validation budget of 10 million decoded notes; adjust `--max-notes` to an appropriate explicit budget for your own trusted chart. Inspect checks the manifest, not the actual records.

Profiles: fast (stored or DEFLATE), balanced (adds bzip2), max (adds XZ/LZMA2). Per block the encoder retains the smallest candidate among those tested. No claim is made that GHX always beats THR or achieves a mathematical compression optimum.

## Implemented in the initial draft

- Psych JSON streaming import and export, without a full in-memory note array.
- Explicit ordered records, exact JSON decimal values, metadata and note fields.
- Independently compressed blocks with offsets and SHA-256 integrity checks.
- Adaptive per-block lossless codecs and bounded block decompression.
- Reference verification against a source JSON.
- Separate structural validator that counts actual decoded records rather than trusting header counts.
- Round-trip and corruption tests; Windows/Linux CI workflow.
- Benchmark CLI with measured byte counts, bits per note and timings.

See [GHX1 format specification](docs/GHX1.md). JSON whitespace and number spellings may change; the chart's values and ordered note records are preserved.

## Roadmap

1. Execute and expand CI and test against real charts; compare with THR/GHB/GHC/GHN.
2. Benchmark reversible column filters and specialized entropy codecs (license review first).
3. Native C++ streaming decoder, timestamp index, and Gods Hand integration.
4. THR/FLP/FSC/MIDI direct import, incremental writer/editor, and stronger resource budgeting.
5. Formal interoperability and independent record-list review.

This reference implementation is experimental. Block offsets enable selective block decoding, not yet temporal seeking. Physical offsets and section fields are finite. The manifest is held in memory; no claim of petabyte-scale validation or arbitrary-precision indexing is made. Do not treat file integrity checks as proof of authenticity or record eligibility.
