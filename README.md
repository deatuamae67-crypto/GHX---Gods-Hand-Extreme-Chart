# GHX — God's Hand Extreme Chart

Experimental standalone lossless FNF chart container for [God's Hand of Principality and Demise](https://github.com/deatuamae67-crypto/Gods-Hand-of-Principality-And-Demise).

**Every note exists. Every note counts once. Every note is preserved.**

GHX preserves one explicit serialized note record per original note, including identical duplicates and ordering. Generic compression exploits byte redundancy. The chart schema contains no note multipliers, count-as-N notes, or procedural generators.

## Layered charts and IUTK measurements

[Reader and CLI](tools/ghxl/GHXL.md) · [Exact statistics](tools/ghxl/measurements.json)

| Sample | Chart bytes | Notes | Peak NPS | Distinct times |
|---|---:|---:|---:|---:|
| Abode GHXL 2585 | 9,774,801 | 1.17705e778 | 2.81128e777 | 13,119 |
| Abode GHXL 2048 | 9,389,318 | 3.23170e616 | 3.23169e616 | 13,119 |
| IUTK v3 | 121 | 17,856 | 17,856 | 1 |
| IUTK v4 | 35 | 17,856 | 17,856 | 1 |
| IUTK v5 single page | 149 | 17,856 | 17,856 | 1 |

The three IUTK examples contain eight counted cells each. GHXL counts were verified structurally from nested frames. These are sample measurements, not leaderboard claims. The Python tooling is separate from the GHX1 codec.

## Pack a playable chart

Use one command. GHX chooses the representation of each block, writes exact bounds for seeking and compresses the manifest when that saves bytes. Both CLIs normally write GHX1 revision 2. Exceptional numbers outside the time index limits can still be stored in revision 1.

```sh
ghx-native pack song.json song.ghx
ghx-native validate song.ghx
```

See the [native build](native/README.md) and [automatic selection and measurements](docs/AUTOMATIC.md). Keep a native `TemporalReader` open across queries to reuse its validated blocks and in-memory range index. Use [`visit_note` or `ghx-native note`](docs/AUTOMATIC.md#looking-up-individual-notes) for zero-based physical positions. After verification, a resident block with summaries supports O(1) lookup by ordinal.

The [God's Hand mod chart benchmark](docs/MOD_CHARTS.md) compares complete file sizes, pack time, verified opening, scans and cached lookups on a reproducible local corpus. Chart files stay outside this repository.

Automatic packing can now use a shared metadata dictionary (`GHXD`). Older readers that understand only `GHXE` and `GHXZ` need a compatibility copy. Run the updated Python tool to change only the manifest and preserve every note block byte for byte.

```sh
python ghx.py metadata song.ghx compatible.ghx
```

The target reader must support the archive's block codecs. See [metadata compatibility](docs/AUTOMATIC.md#metadata-compatibility) for the exact wire contract.

## Quick start (Python 3.10+; optional Zstandard dependency)

```sh
python -m pip install -r requirements-codecs.txt
python ghx.py pack song.json song.ghx
python ghx.py inspect song.ghx
python ghx.py verify song.ghx --against song.json
python validate_ghx.py song.ghx
python ghx.py unpack song.ghx restored.json
python benchmark.py song.json
python -m unittest discover -s tests -v
```

The pack, verify, unpack, independent validator and benchmark commands have a default note budget of 10 million decoded notes; adjust `--max-notes` to an appropriate explicit budget for your own trusted chart. Inspect checks the manifest, not the actual records.

## Storage research and compatibility

The [strict storage and ordinal access experiments](docs/STRICT_STORAGE.md) cover GHXO v6, GHXS v1–v10, joint page and block selection, and bounded direct lookup in Python and C++ after a full audit. For strict JSON import, compare `strict_storage_research.py build song.json song.ghxs --fast --wr-list` with `--maximum` on a fresh output path. The two searches verify every explicit ID and compare the result to the original source.

The [sequential compression experiment](docs/CHORD_STREAM.md) compares ordered chord masks and individual rows under a continuous context mixer. The experimental `.ghcm` file restores to an indexed `.ghx` with `python chord_stream_research.py to-ghx song.ghcm song.ghx`. See the measured gains, counterexamples and resource limits before choosing a storage format.

The maintainer reports format acceptance by the FNF Note World Record List. For each chart, run the [v1.0 data and submission checks](docs/WR_LIST.md) with the original Psych JSON. List staff decide eligibility for each submission.

The [native GHXS v10 reader](docs/NATIVE_STRICT_ENVELOPE.md) restores ordered records and a bounded gameplay cache. Compare its digest with an independent source. The Python verifier also checks original note bytes and submission data.

## Pulseforge Rewrite 2.8.0 (GHX)

For the [full desktop build](https://github.com/deatuamae67-crypto/Gods-Hand-of-Principality-And-Demise/blob/main/docs/wiki/GHX.md), use a fresh destination and select the v10 transport explicitly. The standard optimizer can choose an earlier version of GHXS.

```sh
python -m pip install -r requirements-codecs.txt
python strict_storage_research.py build song.json song.ghxs --engine-v10
python audit_explicit_ordinal.py song.ghxs --source-chart song.json --source-note-bytes
ghx-paged-play song.ghxs --stream-events --event-digest
```

The last command uses the installed desktop tool. The [desktop profile](docs/STRICT_STORAGE.md#desktop-transport) preserves each source array and avoids an optional Brotli dependency. For portable builds use an ordinary, supported resident `.ghx` chart.

<details>
<summary>Historical profiles for compatibility and benchmarks</summary>

The CLI accepts previous explicit profile names for reproducibility. The normal pack command needs no profile. The following table describes the historical searches.


| Profile | Candidates |
|---|---|
| `fast` | Original stored/DEFLATE |
| `legacy-max` | Original v0.1 max: stored, DEFLATE, bzip2, XZ/LZMA2 |
| `balanced` | Stored, standard and filtered DEFLATE, bzip2, including predictive columns |
| `max` | Original and predictive-column codecs, plus raw LZMA2 (ID 21) for predictive data up to 256 KiB |
| `v02-absolute` | Previous Absolute: max plus extra DEFLATE, bzip2 and XZ settings |
| `v03-absolute` | v0.2 Absolute plus static byte rANS and optional Zstandard |
| `v04-absolute` | v0.3 Absolute plus independent column codecs, suffix dictionaries and contextual byte coding |
| `v11-absolute` | v0.4 Absolute plus adaptive range coding and compact mixed-column directories |
| `v12-absolute` | Adds binary predictive columns (16) |
| `v13-absolute` | Adds exact IEEE columns (17) |
| `v14-absolute` | Adds residual plane entropy (18) |
| `v20-absolute` | Prior Absolute including lane-conditioned prediction (19) |
| `v21-absolute` | Adds higher-order context interpolation (20) |
| `v22-absolute` | Adds compact raw LZMA2 blocks (21) and columns/planes (22) |
| `v23-absolute` | Adds patched numeric residuals (23) |
| `v38-absolute` | Prior Absolute including cross-field, compact directories and trained/preset improvements |
| `absolute` | Adds higher-order predictors (30) and explicit record dictionary (35, v0.78 development) |

The historical searches compare complete payloads including filter framing. At identical block boundaries max cannot exceed legacy-max in payload size and absolute cannot exceed max. Use `--block-size` to choose a raw target up to 8388608 bytes. v0.17 Python readers open v0.1–v0.5 files; old readers cannot open new codec IDs. Use legacy-max for v0.1, v02-absolute for v0.2 v03-absolute for v0.3, or v04-absolute for v0.4 compatibility. Zstandard is optional for encoding; decoding IDs 7–8 or a mixed column selecting ID 7 requires it. No claim is made that GHX always beats THR or achieves a mathematical compression optimum.

</details>

## Implemented

- Psych JSON streaming import and export, without a full in-memory note array.
- Explicit ordered records, exact JSON decimal values, metadata and note fields.
- Independently compressed blocks with offsets and SHA-256 integrity checks.
- Adaptive per-block lossless codecs and bounded block decompression.
- Five reversible columns: section, timestamp, lane, sustain, and remaining JSON fields.
- Exact decimal coefficient prediction (timestamp delta-of-delta, lane delta, direct sustain); literal fallback for exceptional numeric spellings.
- No run-length or note multiplicity operation in the chart representation.
- Absolute compression search, legacy-max, v02-absolute, v03-absolute and v04-absolute baselines.
- Independent adaptive codec selection for each of the five predictive columns.
- Static conditional byte rANS (previous-byte high-nibble contexts).
- Adaptive binary range coder combining confidence-weighted order-0/1/2/3 predictors.
- Compact mixed-column directories using canonical variable-length integers.
- Per-block suffix dictionary: one field token per original row, not whole-note aliases.
- Static byte rANS and optional Zstandard (BSD-3-Clause binding; pinned in requirements-codecs.txt).
- Full-container block-size search with independent validation before atomic publication.
- Reference verification against a source JSON.
- Separate structural validator that counts actual decoded records rather than trusting header counts.
- Round-trip and corruption tests; Windows/Linux CI workflow.
- Benchmark CLI with measured byte counts, bits per note and timings.
- C++17 native reader and decoder for codec IDs 0–15; see [native runtime](native/README.md).
- Native cross-language conformance workflow.
- Native incremental writer, all 20 encoder IDs, four adaptive profiles, bounded parallel compression and optional embedded index.
- Exact-decimal temporal index, LRU decoded-block cache and bounded parallel look-ahead.

See [GHX1 format specification](docs/GHX1.md). JSON whitespace and number spellings may change; the chart's values and ordered note records are preserved.

## Roadmap

1. Expand real-chart testing and compare with THR/GHB/GHC/GHN.
2. Add further reversible transforms and specialized entropy codecs (license review first).
3. Tune the desktop runtime's admission time and peak memory for large charts and sustains.
4. Extend source coverage beyond the engine's physical THR and FNC1 imports and paged editor.
5. Formal interoperability and independent record-list review.

This reference implementation is experimental. The native temporal reader supports verified range seeking after an initial full scan or explicit trusted-index opening for revision 2. Physical offsets and section fields are finite. The manifest is held in memory; no claim of petabyte-scale validation or arbitrary-precision indexing is made. Do not treat file integrity checks as proof of authenticity or record eligibility.

### Reproducible benchmarks

`python benchmark.py song.json --profiles legacy-max v02-absolute v03-absolute v04-absolute absolute` compares the original and new profiles on the same input. `python bench_synthetic.py --notes 20000` produces five small synthetic fixtures (regular, dense, irregular, typed, contextual) with explicit individual notes; these are not record-list charts. Both scripts validate equivalence before reporting measured sizes.

Try complete archive sizes with:

```sh
python ghx.py pack song.json song.ghx --profile absolute --optimize-blocks 262144 1048576 4194304 8388608
```

This performs multiple full source scans and keeps the smallest complete validated file. Keep the source unchanged. The search is finite and can be slow. The pure-Python arithmetic search currently tests streams up to 65536 bytes, to bound search cost. Brotli, PAQ/CMIX, more sophisticated adaptive models and native optimization remain future experiments; no claim of beating THR is made.

## Native runtime v0.17

Revision 1 is unchanged from v0.5. Optional container revision 2 adds persistent temporal bounds; the block codecs are unchanged. The native runtime reads GHX files block-by-block and exposes exact JSON note records without converting timestamp values to floating point. A separate native C++17 compressor supports all twenty codec IDs, bounded parallel block compression and incremental Psych JSON import. Exact start-time seeking, a bounded LRU cache and explicit parallel prefetch are implemented in the native API. Persistent indexing and sustain-overlap queries are implemented. A transactional Python block editor and native block-target optimizer are now available. Native counts use uint64 and the parser has explicit depth/node bounds; the Python reference is the authority for exceptional JSON inputs.


## Persistent temporal index (v0.8)

```sh
python ghx.py pack song.json song.ghx
python ghx.py index legacy.ghx indexed.ghx
python validate_ghx.py indexed.ghx
ghx-native overlap indexed.ghx 1000 2000
ghx-native range indexed.ghx 1000 2000 --trusted-index
```

The optional revision 2 index stores exact start bounds and the latest sustain endpoint per block. It adds no notes and leaves compressed blocks unchanged. Automatic packing prefers revision 2. Historical profiles retain their earlier defaults. Verified temporal opening is the default; --trusted-index is an explicit opt-in for trusted, previously validated immutable files, not a record-count certificate. The entire index and manifest must still be loaded. See the format specification and native documentation for limits.


## Native compression (v0.9)

Build the native target as described in [native/README.md](native/README.md), then:

```sh
ghx-native pack chart.json chart.ghx --workers 4
python validate_ghx.py chart.ghx
python native_pack_benchmark.py build/native/ghx-native --notes 20000
```

The native writer uses the existing wire format and retains exact decimal lexemes in note arrays. Its Absolute search is a finite native policy, not guaranteed to match the Python Absolute profile byte-for-byte or beat it. The two implementations can select different codecs and preserve different JSON escape spellings. The CLI writes to a temporary directory, validates the completed archive, and publishes a new destination via a same-filesystem hard link; existing destinations are never overwritten. Filesystems without hard-link support are not supported for native publication. The C++ streaming Writer API emits to a caller-owned binary stream and requires caller validation before publication. Worker count is 1–4, default 1; each worker has separate codec scratch memory. The manifest cap and uint64 counts remain. Real-chart THR comparisons, engine integration and record-list approval remain outstanding. Native block-size optimization is available in v0.10.


## Transactional compressed chart editing (v0.10)

The editor operates directly on GHX revision 1 or 2. Use a JSON edit plan:

```json
{"operations":[
  {"op":"insert","index":0,"section":0,"note":[125,0,0]},
  {"op":"replace","index":2,"section":0,"note":[500,1,100]},
  {"op":"delete","index":3}
]}
```

```sh
python ghx_edit.py original.ghx edited.ghx edits.json
ghx-native pack chart.json optimized.ghx --profile absolute --workers 4 --indexed --optimize-blocks 262144 1048576 4194304 8388608
```

Ordinals are zero-based in the original decoded record stream, not timestamps.
Every insert or replace contains exactly one explicit note; deletion/replacement
targets an existing record, including a specific duplicate. Insert at the
original total to append. Multiple inserts at one ordinal preserve plan order;
they precede the original or replacement record at that ordinal. Conflicting
destructive edits, invalid section order, and additions to nonexistent sections
are rejected. Section metadata is unchanged. The source must remain immutable.
Untouched compressed blocks are copied verbatim; edited blocks are recompressed,
splitting as necessary, and their temporal bounds rebuilt. The complete result
is independently validated and its decoded record-stream digest checked before
publication via a same-filesystem no-overwrite hard link. This is a new archive
transaction, not in-place mutation. A full input scan and output verification
are still required. No expanded chart file is created. The plan is bounded to
8 MiB / 100,000 operations; normal note and manifest limits apply. Crash before
publication leaves the original intact but may leave a temporary directory.
Hard links are required; power-loss durability of directory entries is not
guaranteed.

The native optimizer tests 1–16 explicit block targets, validates each candidate,
checks the source SHA-256 after each pass, and retains the smallest complete
file (smaller target wins ties). It requires immutable input and repeated full
scans. It does not claim global optimality.


## Direct THR interoperability (v0.11)

```sh
python -m pip install -r requirements-codecs.txt
python ghx_thr.py import chart.thr chart.ghx
python ghx_thr.py export chart.ghx chart.thr --method zstd
python thr_benchmark.py --notes 20000
```

The Python converter reads and writes numbered TBL v1 THR archives, directly
between compressed formats, with no intermediate expanded JSON file. It
preserves the selected part's individual note sequence, section assignment,
numeric values, supported section properties and song metadata/events.
Supported ZIP methods: store (0), DEFLATE (8), LZMA (14) and optional Zstandard
(93). See [THR compatibility profile](docs/THR.md) for precise restrictions.

THR binary64 timestamps and binary32/binary64 sustains are decoded as exact
decimal representations of their binary values. GHX export refuses values
that are not exactly representable in binary64, arbitrary additional note
fields, and unsupported section/root metadata. The converter does not support
THR Haxe extras.bin, legacy timed sections or arbitrary THR extensions. It
does not reconstruct an identical original ZIP archive, nor imply external
record-list acceptance. The native C++ engine integration is still pending.


## Binary predictive columns (v0.12)

Codec 16 adds an exact integer-grid representation for suitable numeric
columns, independently selected against the previous decimal predictor.
The common decimal scale and greatest common divisor are factored out;
zero-, first-, second-order and XOR predictions produce unsigned residuals.
Chunks of up to 128 residuals use adaptive bit packing, Golomb–Rice or
byte planes. Original decimal spelling is restored, including trailing zeros.
Arbitrary precision, scientific-notation and negative-zero tokens retain the
existing lossless column fallback. No float conversion or quantization occurs.

```sh
python ghx.py pack chart.json chart.ghx --profile absolute
python ghx.py pack chart.json legacy.ghx --profile v11-absolute
ghx-native pack chart.json chart.ghx --profile absolute --workers 4
python thr_benchmark.py --notes 20000
```

The Python and C++ Absolute profiles retain their previous candidates;
v11-absolute freezes the previous search in each implementation. Codec 16
is optional and selected only when its complete payload is smaller and
roundtrips exactly. Old readers do not support codec 16; use v11-absolute
for compatibility. Candidate selection is heuristic, not globally optimal.
See [codec 16 specification](docs/BINARY.md).

A 20,000-note synthetic irregular fixture fell from 60,553 bytes (v0.11)
to 42,251 bytes (v0.12), compared with THR LZMA 48,831 bytes. The GHX
v0.12 also remained smaller on the regular, dense and typed fixtures.
These measured results are not a universal compression guarantee.


## Exact IEEE binary64 columns (v0.13)

Codec 17 adds reversible IEEE binary64 lexical columns alongside codec 16. The original decimal bytes must match an exact binary64 rendering; ordinary nonrepresentable decimals such as `0.1`, arbitrary precision values and unsupported spellings retain the previous lossless candidates. The decoder reconstructs exact decimal text, not a rounded display value. XOR and modular first/second differences compete with raw words, packed bits, byte planes, varints and per-chunk adaptive selection. No new note-count shortcuts or dependencies are introduced.

Use `--profile v12-absolute` for readers supporting only codec IDs 0–16. The explicit Absolute search retains v0.12 candidates and may use codec 17 if the full payload is smaller. See [IEEE codec specification](docs/IEEE.md).

```sh
python thr_benchmark.py --notes 20000
python thr_benchmark.py --source-thr chart.thr --part 0
```

The second command compares the selected supported THR part with old/new GHX and re-exported THR. The original ZIP size is reported separately because it may contain other parts. It does not write expanded JSON. At v0.13 metadata overhead and the original manifest budget were unchanged.


## Residual plane entropy models (v0.14)

Codec 18 adds mode 3 to the existing binary column directory. Finite exact IEEE words compete under six predictors (including ZigZag-folded modular differences), common zero-low-bit factoring, global byte planes and independently chosen stored, DEFLATE, Zstandard, rANS or conditional rANS streams. Each plane may additionally be bit-packed. The conditional model uses the previous byte's high nibble; it does not infer whole notes or replace records. All prior candidates remain available. Use `--profile v13-absolute` for compatibility with v0.13 readers. See [ENTROPY.md](docs/ENTROPY.md).

Metadata compression and cross-field conditional models are not implemented in this revision. The container revisions, block and manifest limits, record format and validation requirements remain unchanged. The new search is finite and may cost additional compression time.


## Cross-field prediction and compact manifests (v0.15)

Codec 19 conditions timestamp and sustain prediction on the decoded lane. Four combinations of first/second-order time prediction and zero/first-order sustain prediction compete with earlier candidates. Sixteen bounded context states are selected by a deterministic hash of the exact lane token. Every original record is reconstructed in order; no lane sorting, note deduplication or rounding occurs. Use `--profile v14-absolute` for codec compatibility with v0.14 readers.

The optional `GHXZ` footer identifies a zlib-compressed manifest, supported by Python and native readers. `python ghx.py metadata source.ghx compact.ghx` validates and copies the original blocks byte-for-byte, compressing only the manifest when smaller. Add `--plain` to restore the previous plain manifest. In v0.15 this was a separate Python repack operation. In v0.16 all standalone writers can opt in directly. Old readers reject GHXZ; plain repacking does not change note codecs. Since v0.17 the default 64 MiB stored/expanded manifest resource budget is configurable.

```sh
python ghx.py pack chart.json chart.ghx --profile absolute --indexed
python ghx.py metadata chart.ghx compact.ghx
python cross_benchmark.py --notes 5000
```

See [CROSS.md](docs/CROSS.md). The v0.14 benchmark confirmed 173,348 bytes versus THR LZMA 174,904 bytes on the 20,000-note IEEE synthetic fixture, with no regressions on four other synthetic fixtures. Results do not establish universal superiority.


## v0.16 — standalone writer parity and bounded regression

```sh
python ghx.py pack song.json song.ghx --profile absolute --indexed --compressed-manifest
ghx-native pack song.json native.ghx --profile absolute --workers 4 --indexed --compressed-manifest
python ghx.py index song.ghx indexed.ghx --compressed-manifest
python ghx_edit.py song.ghx edited.ghx edits.json --compressed-manifest
python ghx_thr.py import song.thr imported.ghx --indexed --compressed-manifest
python scale_benchmark.py --notes 250000 --native build/native/ghx-native
```

All standalone writer paths above accept optional compressed manifests,
with automatic plain fallback if compression is not smaller. Automatic
packing and editing choose the smaller manifest envelope. The native optimizer
and Python optimizer compare the complete files with the requested
manifest option. The Python pack and optimize APIs now enforce an explicit
note budget (default 10 million, configurable with --max-notes). Python
optimization is limited to 16 distinct block targets and fingerprints
the source before and after each pass and final verification. Input
immutability remains required. Existing Python pack/index publication
uses atomic replacement; native pack, editor, THR import and metadata
repack use no-overwrite hard links.

The bounded scale benchmark compares independently decoded record SHA-256
with the explicitly generated source sequence and validates both complete
archives. It never writes an expanded output chart. Timings use a fast
profile, not Absolute, and Linux peak RSS refers to the Python harness,
not the native child process. The maximum benchmark size is 250,000
individual notes; this is not evidence of TB/PB scale.

See [standalone release gates](docs/RELEASE_GATES.md). Integration in the
Gods Hand engine is deliberately deferred until standalone requirements
are met. No external record-list acceptance is implied.


## v0.17 — configurable manifest resource budgets

The former 64 MiB hard implementation cap is now a default resource
budget, not a file-format limit. Set the same environment variable for
the packer, reader, standalone independent validator, indexer, editor,
THR converter and native runtime:

```sh
# Linux / macOS
export GHX_MAX_MANIFEST_BYTES=268435456
python ghx.py pack song.json song.ghx --profile absolute --indexed --compressed-manifest
python validate_ghx.py song.ghx
ghx-native validate song.ghx
```

```powershell
# Windows PowerShell
$env:GHX_MAX_MANIFEST_BYTES = "268435456"
.\ghx-native.exe validate song.ghx
```

Choose the budget for available RAM: the number measures stored and
expanded manifest bytes, not total process RSS. Native parsing also
has a configurable node budget (GHX_MAX_MANIFEST_NODES); the default
scales with the byte budget above 64 MiB. Fixed block/record limits
remain. GHXE uses a 64-bit envelope length. GHXZ still has a 32-bit
expanded length, so writers fall back to GHXE if it cannot be encoded.
No wire version or codec has changed; older readers still enforce
their own previous limits. Very large metadata is still materialized
in memory, so paged metadata and hierarchical indexing remain future
work. See [manifest budgets](docs/MANIFEST_BUDGET.md).

External record-list evaluation is deferred until the standalone
format is complete. Engine integration remains deferred.


## Experimental paged directory (v0.18 development)

A separate Python revision 3 implementation preserves all existing note
blocks and codecs while paging the block directory and exact temporal bounds.
Direct packing spools pages and directory entries to temporary disk instead
of building a flat manifest index. Pages choose between JSON and differential
binary representations (PGD1), with optional DEFLATE. The root has a 64-bit
expanded length. The reader caches a bounded number of pages, but still
loads the chart skeleton and scans directory entries when opening.

See [PAGED.md](docs/PAGED.md) for wire details, commands and limitations.
This is experimental and optional; revision 1/2 remains the stable format.
Native revision 3 reading and exact temporal queries are supported, with
optional derived page summaries under the index budget. Native writing is now implemented in v0.19; persistent hierarchy, section
metadata paging and large real-chart validation remain outstanding. The format's
primary goal remains maximum practical lossless compression with every
individual note preserved. Engine integration and external record-list
evaluation remain deferred until standalone completion.

Native revision 3 commands are documented in [PAGED.md](docs/PAGED.md).
The new in-memory page-summary level adds zero bytes to the archive.


## v0.19 — native paged writing and full-layout optimization

```sh
ghx-native pack chart.json chart.ghx --profile absolute --indexed --page-rows 256 --workers 4
ghx-native pack chart.json smallest.ghx --profile absolute --indexed --optimize-layouts --optimize-blocks 262144 1048576 4194304 8388608
python ghx_paged.py optimize chart.json smallest-python.ghx --profile absolute --block-sizes 262144 1048576 4194304 8388608 --page-targets 0 64 256 1024
```

The native writer spools directory pages and fixed entries to temporary disk,
selects JSON or PGD1 with optional DEFLATE per page, and uses the existing
revision 3 root envelope. It verifies the complete ordered source-record
SHA-256 against decoded records before publication. Layout search compares
full archive sizes across the requested block targets and flat (compressed
manifest with plain fallback) or paged layouts. The native CLI tests widths
0, 64, 256, 1024; the Python CLI allows explicit widths. Indexing must be held
constant across candidates. Ties prefer smaller block targets and then
smaller page widths. This finite search is opt-in and does not guarantee
mathematical global optimality. It re-encodes notes for each candidate and
fails closed if a candidate cannot be constructed or verified. The previous
pack defaults are unchanged. Revision 3 remains experimental; see PAGED.md.


## v0.20 — adaptive block segmentation

Use --adaptive-blocks to test bounded record-aligned subdivision of each
raw block window. --optimize-segments additionally compares complete fixed
and adaptive archives, selecting the smallest validated file. This is
compatible with existing codecs and revisions; no notes are generated,
merged or dropped. See [SEGMENTATION.md](docs/SEGMENTATION.md).


## v0.21 — higher-order context interpolation

Codec 20 adds adaptive order 0..5 context models for independent byte
streams within the binary column and IEEE residual-plane directories.
Use v20-absolute for the previous codec search. Absolute compares the
new candidate with all earlier candidates and preserves exact record bytes.
The model has bounded count tables and a bounded encoder search policy.
See [CONTEXT.md](docs/CONTEXT.md) for wire details and benchmark scope.


## v0.22 — compact raw LZMA2

New codec IDs 21 and 22 remove XZ container overhead from LZMA2 streams.
The existing GHX SHA-256 record integrity checks remain. Dictionaries are
inferred from declared decoded lengths and bounded to 8 MiB. Absolute
compares the new candidates with the previous set; v21-absolute retains
codec IDs 0..20. See [RAW_LZMA.md](docs/RAW_LZMA.md) for wire details and
matched synthetic GHX/THR benchmark commands.


## v0.23 — patched numeric residuals

Codec 23 adds a lossless low-bit/high-exception representation for
fixed-point and IEEE binary64 residual chunks. The low width minimizes
the exact raw chunk size, including explicit exception positions and
high parts. Absolute retains the previous candidates; v22-absolute
excludes the new codec. See [PATCHED.md](docs/PATCHED.md).


## v0.24 — compact binary directories

Codec 24 removes redundant mode/codec and length fields without changing
any stored column streams. It competes with the prior six binary
directory candidate families in Absolute. Use v23-absolute to retain
the previous codec search. See [COMPACT_DIRECTORY.md](docs/COMPACT_DIRECTORY.md).


## v0.25 — experimental compact physical blocks

Revision 4 retains the paged directory and full SHA-256 but replaces the
52-byte BLK1 header by a 35..40 byte header. The payload length follows
from block offsets. Python and native pack support --compact-blocks;
--optimize-headers compares complete paged layouts. Python reframe
converts between revisions 3/4 without recompressing notes. Defaults
remain unchanged. See [compact framing specification](docs/COMPACT_BLOCKS.md).


## v0.26 — multi-field context prediction

Codec 25 conditions numeric predictors on the current lane, optional
exact suffix and optional previous lane. It preserves all existing
record and integrity semantics. Absolute adds sixteen candidate modes;
v25-absolute excludes the new ID. See [multi-field specification](docs/MULTIFIELD.md). Synthetic compression tests do not close real-chart or scale gates.


## v0.27 — shared preset models

Codec 26 adds eight immutable rANS models to the compact column
directory. Blocks remain independently decodable, with no external
model table or prior-block state. Absolute compares the new candidate;
v26-absolute retains the previous codec set. See [PRESET.md](docs/PRESET.md). Archive-trained models, real charts, extreme-scale and security gates remain open.


## v0.28 — archive-trained statistical models

Experimental revision 5 and codec 27 store a shared bank of five
trained rANS frequency tables in the authenticated root. Python
train_models.py compares the entire candidate against its revision 4
source. The native reader supports independent block decoding using
the bank; native training/writing remains outstanding. See [TRAINED.md](docs/TRAINED.md). No change to prior codecs or default writers.


## Corpus audit and scale regression

Use `corpus_audit.py` on local JSON/THR files to compare complete flat,
paged, compact and trained GHX candidates and supported THR exports.
Use `extreme_scale.py` to test explicit-note streaming at chosen scale.
See [CORPUS_AUDIT.md](docs/CORPUS_AUDIT.md). No new wire revision.


## v0.29 — experimental section metadata pages

Revision 6 pages the section skeletons using a separate hashed directory.
Python direct pack and selective reading avoid materializing all sections;
full chart access and restore still materialize them. Native reading is supported; native writing and
trained-bank integration remain outstanding. See [SECTION_PAGES.md](docs/SECTION_PAGES.md).


## v0.29.2 — native section metadata writing

Native pack now accepts --section-rows to write revision 6 incrementally.
It verifies the exact section page sequence and ordered individual note
records before publishing. See [SECTION_PAGES.md](docs/SECTION_PAGES.md). Combining trained models with section paging remains outstanding; no new revision or codec is introduced.


## v0.30 — combined section paging and trained models

Experimental revision 7 combines the existing section pages and shared
trained model bank. Python train_models.py accepts revision 6 sources
and selects by complete file size. Native reading and Python global
section/training search are supported. Native training remains pending.
See [COMBINED.md](docs/COMBINED.md). No new codec or change to earlier revisions.

### Native global trained layout search (v0.32)

```sh
ghx-native pack chart.json best.ghx --profile absolute --indexed --optimize-blocks 262144 1048576 --optimize-layouts --optimize-headers --optimize-segments --section-targets 64 256 --train-models
```

This opt-in finite search compares complete validated layouts, not theoretical
compression optima. See [COMBINED.md](docs/COMBINED.md) for costs and limits.

### Optional persistent temporal hierarchy (v0.33)

The native GHXI auxiliary index accelerates selective range/overlap queries
on previously verified immutable indexed paged archives, without modifying
the GHX file or note semantics. See [HIERARCHY.md](docs/HIERARCHY.md).

### Single-file hierarchy (v0.34)

Use `ghx-native embed-hierarchy chart.ghx integrated.ghx` or
`python ghx_hierarchy.py embed chart.ghx integrated.ghx` to embed the
optional GHXI index. Explicit verification, fast queries and exact GHX
extraction are supported. See [HIERARCHY.md](docs/HIERARCHY.md).

### Native selective editor (v0.35)

`ghx-native edit source.ghx target.ghx plan.json` preserves untouched physical
blocks and existing metadata while applying explicit original-ordinal edits.
See [NATIVE_EDIT.md](docs/NATIVE_EDIT.md).

### Higher-order prediction (v0.39)

Codec 30 adds exact higher-order and adaptive numerical prediction to
Absolute. Use `v38-absolute` to retain the previous candidate set.
Both Python and C++ preserve that historical search. Only current
`max` and `absolute` try the extra short-column LZMA2 settings.
The codec 21 mode byte and four-byte column length both count toward
the candidate size.
See [PREDICTOR_CODEC.md](docs/PREDICTOR_CODEC.md).

### Grouped directories (v0.40)

Revision 8 preserves compact base layouts 4–7 while grouping authenticated page directories. Use `ghx-native reframe-groups` or `python ghx_grouped.py`; opt in to global search with `--group-targets 16 64 256`. See [GROUPED_DIRECTORY.md](docs/GROUPED_DIRECTORY.md).

Revision 8 direct native edits and Python/native training preserve group width (v0.41). Regenerate GHXI/GHXH after modifications. See [GROUPED_DIRECTORY.md](docs/GROUPED_DIRECTORY.md).

## Standalone distribution snapshot (v0.45)

Install the CI-built Python wheel or use the native installation bundle. `ghx-tool validate` and `ghx-tool unpack` accept ordinary revisions 1–8; `--embedded` handles GHXH. See [distribution instructions](docs/DISTRIBUTION.md). Public release remains gated on licensing and final validation.
