# GHX native runtime

The C++17 CLI and library read, write, edit and validate GHX1 archives. [Automatic packing](../docs/AUTOMATIC.md) is the default. Keep a `TemporalReader` open for repeated playback queries. It indexes groups of up to 128 consecutive records in the decoded block cache, subject to the existing memory budget. Verified revision 2 opening keeps a prefix of decoded blocks in that cache so the first window can reuse them. A zero-byte cache disables retention.

Flat archives can use the [GHXD preset manifest](../docs/AUTOMATIC.md#metadata-compatibility). The current native and Python readers also accept GHXE and GHXZ. For older readers run `python ghx.py metadata input.ghx compatible.ghx` with the current tooling.

## Build

On Debian/Ubuntu:

~~~sh
sudo apt-get install cmake ninja-build zlib1g-dev libbz2-dev liblzma-dev libzstd-dev libssl-dev rapidjson-dev
cmake -S native -B build/native -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build build/native
~~~

On Windows, the CI workflow uses MSYS2 UCRT64 with the corresponding mingw-w64-ucrt-x86_64 packages: gcc, cmake, ninja, zlib, bzip2, xz, zstd, openssl and rapidjson. Run the same CMake commands in the UCRT64 shell. The executable is ghx-native.exe; its runtime DLLs must be available. MSVC/vcpkg builds have not yet been verified.

## CLI

~~~sh
build/native/ghx-native pack chart.json chart.ghx
build/native/ghx-native inspect chart.ghx
build/native/ghx-native validate chart.ghx --max-notes 10000000
build/native/ghx-native records chart.ghx > notes.bin
build/native/ghx-native block chart.ghx 0 > first-block.bin
~~~

The records and block commands emit a binary stream of u32 little-endian section, u32 little-endian JSON byte length, and the exact JSON note array bytes. Do not treat it as a new chart format. Discard stdout if a command fails; partial outputs may have been emitted before a later block is found invalid. The inspect command exposes a declared count, not a verified count.

## Library

~~~cpp
#include <ghx/reader.hpp>
#include <iostream>

ghx::Reader reader("song.ghx");
auto count = reader.visit_all([](const ghx::NoteRecord& note) {
    // Each callback is one original note, including exact duplicates.
    // Copy note.json if it must remain alive after this callback.
    std::cout << note.section << ": " << note.json << '\n';
}, 10000000);
~~~

The ghx_native CMake target provides the headers and implementation. Readers are not thread-safe. Each read decodes one bounded block and checks SHA-256, record framing, note structure and count. visit_all checks global count and section ordering; visit_block does not verify other blocks. Streaming callbacks are not transactional. The application must discard their effects on failure or validate before using them. JSON numbers are preserved as their original lexical bytes in emitted records, with no floating-point conversion. Metadata is available as the original manifest JSON.

The native reader enforces uint64 total counts and offsets, the existing 8 MiB block bound, a configurable manifest byte budget (default 64 MiB), a JSON depth limit of 128 and a configurable manifest node budget (default 4 million at the default byte budget). RapidJSON may reject exceptional numeric or Unicode inputs that the Python reference accepts. No claim is made of arbitrary-precision native counts or identical acceptance of all exceptional Python JSON values. Memory usage includes a parsed manifest, one block, and decoder scratch space; it is not constant in manifest size.

## Conformance

~~~sh
python -m pip install -r requirements-codecs.txt
PYTHONPATH=. python tests/native_conformance.py build/native/ghx-native
~~~

The test script forces every codec ID and compares decoded records byte-for-byte, exercises malformed archives, and tests actual Python encoder output. It does not establish record-list eligibility or performance at extreme scale.

To compare full structural validation against the Python validator (median wall-clock time, including native process start):

~~~sh
python native_benchmark.py build/native/ghx-native chart.ghx --repeats 3
~~~

This benchmark does not include rendering, gameplay, chart compression or temporal seeking. The fixture used in CI is synthetic and has 100,000 explicitly enumerated notes.

Dependencies are linked rather than vendored: zlib, bzip2, liblzma, Zstandard, OpenSSL and RapidJSON. Their own licensing terms apply; review dependencies and notices before redistributing binaries.


## Temporal streaming (v0.7)

The archive wire format is unchanged. The new TemporalReader builds an in-memory
index of exact minimum/maximum start timestamps per block by validating all
individual records once. It does not retain the full chart. The index is sorted
by minimum timestamp with prefix maximum bounds, so unsorted or overlapping
blocks are handled without assuming chronological order. Queries preserve archive
order and duplicates, use the half-open interval [begin,end), and select note
start times only (not sustain overlap).

~~~cpp
#include <ghx/temporal.hpp>

ghx::StreamingOptions options;
options.cache_bytes = 32u << 20;
options.index_bytes = 64u << 20;
options.workers = 2;
ghx::TemporalReader chart("song.ghx", options);
chart.prefetch("1000", "2500", 4);
chart.query("1000", "1500", [](const ghx::NoteRecord& note) {
    // one callback per original note; copy the JSON if retaining it
});
auto stats = chart.stats();
~~~

~~~sh
build/native/ghx-native range chart.ghx 1000 1500 > window.bin
~~~

The CLI builds a fresh index for every invocation; applications should reuse
one TemporalReader across successive windows. Timestamp comparisons use exact
normalized decimals, not binary floating point. Query bounds accept JSON number
syntax with exponent magnitude at most 1,000,000,000 and the existing 1 MiB
note-length bound. The original note bytes are unchanged. Index construction
retains a pair of bounds per block and two block-index vectors, not per-note
timestamps. Worst-case query candidate discovery may be linear in blocks if
their time intervals overlap widely.

The cache uses LRU eviction and charges retained string capacity, cache-entry
size and a conservative bookkeeping allowance. Index and cache budgets are
separate. They do not bound total process RSS: manifest parsing, index build
temporaries, candidate lists, decoder scratch and in-flight blocks are
additional. A block larger than the cache budget is read without caching.
The prefetch method is synchronous from the caller's perspective, parallelizes
up to 1–4 block reads per batch, and is bounded by the requested max_blocks.
Each worker owns a separate Reader and may parse a separate manifest. No
persistent background thread or hard real-time guarantee exists. Concurrent
queries and prefetches on the same TemporalReader share in-flight block loads.
Waiters receive the same validated block or error. Failed loads can be retried.
Clearing the cache evicts completed entries. A pending read can still populate
it afterwards. Visitors run outside the locks and can re-enter the reader.
Keep the archive and path immutable and the reader alive until all calls return.
Opening never writes an index. The default opening verifies all records, even
with an embedded index. Query callbacks are nontransactional on failure.
Stats count successful post-index decodes once per load.


## Persistent temporal bounds (v0.8)

Set `StreamingOptions::trust_embedded_index = true` only for a trusted,
previously validated immutable revision-2 archive. This avoids initial block
decompression; manifest parsing and index construction still take time.
`TemporalReader::fully_verified()` is false in this mode and `notes()` is
only the declared total. Revision-1 files fall back to verified scanning.
With default options the reader recomputes all bounds, including endpoints,
and compares them with any stored index before serving a query.

```cpp
ghx::StreamingOptions options;
options.trust_embedded_index = true;
ghx::TemporalReader chart("indexed.ghx", options);
chart.prefetch("1000", "3000", 4, ghx::QueryMode::overlaps);
chart.query("1000", "2000", visitor, 10000000, ghx::QueryMode::overlaps);
```

The optional overlap mode includes a positive sustain active at the start of
the requested window. Notes whose sustain ends exactly at the start are
excluded unless their start itself is in the window. Negative sustains are
point events for seeking, without modifying their stored values. All endpoint
arithmetic is exact and rejects additions requiring an alignment span over
4096 decimal digits. The limit also applies to the v0.8 temporal reader for
legacy archives; the ordinary raw-record Reader remains available for legacy
inputs outside that temporal profile.

The ordinary Reader checks archive framing and records but does not recompute
embedded temporal bounds. Use the default TemporalReader, the CLI validate
command, or the independent Python validator to fully verify those bounds.
Trusted mode still checks each accessed block's hash, records and actual
bounds. It cannot certify omitted blocks, global ordering or the global
note count. Index strings are retained in the Reader's manifest-related
memory, separately from the normalized temporal index budget. Total RSS
remains higher than the cache/index budgets.


## Native compressor v0.9

The wire format is unchanged. The native CLI accepts a Psych JSON chart
and writes a new GHX archive, with optional revision 2 temporal bounds.

~~~sh
ghx-native pack chart.json chart.ghx --workers 4
~~~

The native reader validates compact numeric notes with short exponents
and an optional plain ASCII type directly. Escaped text, Unicode, extra
fields and other JSON use the general parser. Each occurrence still passes
the record length, section, order and count checks.

Balanced and max compare filtered DEFLATE with the original candidates.
For predictive columns up to 256 KiB, max and absolute also try raw LZMA2
with smaller literal contexts. These streams use codec 21 with its existing
dictionary rules. The size comparison includes all five framing bytes.

Profiles fast, balanced, max and absolute select among stored, DEFLATE, bzip2,
XZ, Zstandard, rANS, contextual byte coding and adaptive binary arithmetic
coding. Predictive columns, compact mixed columns and suffix dictionaries are
available in the appropriate profiles. The native encoder supports forced
encoding of IDs 0–19 through encode_block_as(). Arithmetic candidates in the
adaptive search are capped at 65536 bytes. The native search is not identical to
the Python search, and no ratio or speed superiority is guaranteed.

The source parser streams one JSON note at a time, keeping metadata and block
offsets/index bounds in memory. It removes insignificant whitespace outside
JSON strings and preserves exact numeric spellings and note ordering; it uses
the existing native JSON validation limits. Empty/absent sectionNotes remain
distinct. Unsupported JSON must be rejected, not silently rounded. The chart
source should be immutable throughout conversion.

~~~cpp
#include <ghx/writer.hpp>
// out is a fresh binary std::ostream
ghx::WriterOptions options;
options.profile = ghx::CompressionProfile::absolute;
options.workers = 3;
options.indexed = true;
ghx::Writer writer(out, options);
writer.append(0, "[125,0,0]");
writer.append(0, "[125,0,0]"); // duplicate remains another record
writer.finish(R"({"song":{"notes":[{"sectionNotes":[]}]}})");
~~~

The low-level Writer requires an empty stream, valid section indices, and a
valid Psych skeleton at finish; the caller must validate the completed archive
and discard output if any operation fails. The CLI performs full structural
validation (including index bounds when indexed) before publishing by an
atomic no-overwrite hard link to a new path. Hard-link support is required.
No expanded JSON is written to disk. At most four block jobs run concurrently;
results are emitted in original block order. Each codec can allocate additional
scratch space (notably XZ); total memory is not bounded by the block size alone.
Native full-file block-size search is available in v0.10 (see below). The default 10 million note
budget may be increased explicitly. The native runtime is not yet a Gods Hand
plugin.

~~~sh
PYTHONPATH=. python tests/native_writer_conformance.py build/native/ghx-native build/native/ghx-encoder-test
python native_pack_benchmark.py build/native/ghx-native --notes 20000
~~~


## v0.10 full-container search and editor interoperability

```sh
ghx-native pack chart.json best.ghx --profile absolute --workers 4 --indexed --optimize-blocks 262144 1048576 4194304 8388608
```

The optimizer accepts at most 16 targets (1 byte through 8 MiB); actual records
may exceed a tiny target, within the wire-format block bound. It validates each
candidate through the existing native pack path, fingerprints the source before
search and after each candidate, then publishes only the smallest complete
archive. The JSON result includes block_size, bytes and actual_notes. It uses
the same no-overwrite hard-link publication as the writer. Input must remain
immutable; SHA-256 checks are not a filesystem lock. Candidate compression is
sequential across targets, parallel within each candidate.

The Python ghx_edit.py editor can read and modify archives created by the native
writer. The C++ reader reads its output without format changes. Native editing
API, direct THR conversion, crash-resumable transactions and engine integration
are future work.


## v0.12 binary predictive columns

The native encoder and decoder implement codec 16 as described in [BINARY.md](../docs/BINARY.md). Native `--profile v11-absolute` preserves the old search; `--profile absolute` additionally considers the reversible fixed-point transform. Candidate choices can differ from Python. Older readers require v11-absolute. No new dependencies are needed.


## v0.13 exact IEEE columns

Codec 17 is supported by the native encoder and decoder. IEEE decimal rendering uses bounded integer arithmetic, with no decimal rounding or locale-dependent float formatting. The encoder uses binary64 parsing only to propose a candidate, then compares the exact rendered bytes with the input token. The `v12-absolute` profile retains the previous search. See [IEEE.md](../docs/IEEE.md).


## v0.14 residual plane entropy

Codec 18 supports six exact IEEE word predictors and independent bit-packed or byte-plane entropy streams, including contextual byte rANS. The native and Python candidate searches may differ. `v13-absolute` freezes the previous native search. No new dependencies are required. See [ENTROPY.md](../docs/ENTROPY.md).


## v0.15 cross-field prediction

Codec 19 is implemented by both native encoder and decoder. `v14-absolute` freezes the preceding search. Native readers also support the optional GHXZ compressed manifest with a configurable stored/expanded byte budget since v0.17. Since v0.16 native pack supports --compressed-manifest directly; automatic packing keeps the smaller envelope. See [CROSS.md](../docs/CROSS.md).


## v0.16 writer parity

Set `WriterOptions::compressed_manifest = true` or pass
`--compressed-manifest` to native pack. The writer emits GHXZ only if the
complete compressed payload (including the four-byte size field) is
smaller than the plain JSON manifest. Since v0.17 the same configurable manifest budget applies.
The option also works with --optimize-blocks. Both revisions use the
same metadata envelope as the v0.15 Python repack command.


## v0.17 resource budgets

Set GHX_MAX_MANIFEST_BYTES to a positive decimal byte count before invoking
native code. The optional GHX_MAX_MANIFEST_NODES overrides the manifest JSON
node budget. Do not modify environment variables concurrently with an operation.
GHXZ uses a u32 expanded length; larger manifests use plain GHXE. Native
compression and inflation use bounded chunks and do not rely on zlib's
aggregate counters. See [MANIFEST_BUDGET.md](../docs/MANIFEST_BUDGET.md).


## v0.18 experimental paged reading

Native validate, records, block, inspect, range and overlap accept revision 3.
The Reader loads one directory page at a time and authenticates the entire
directory by streaming. The default TemporalReader validates all records
then optionally retains page summaries within its index budget. Small
budgets fall back to page scans. Trusted-index opening is not validation.
See [PAGED.md](../docs/PAGED.md) for the full limitations. Native pack also writes experimental revision 3 when --page-rows is set (v0.19).


## v0.19 native paged writing

Set WriterOptions::page_rows to 1..4096 or use --page-rows N to write
revision 3. Zero keeps the legacy flat writer. The paged writer spools to
OS temporary files and bounds its current page; large bound strings can
require a smaller page width. Root metadata is still materialized.
--optimize-layouts compares a flat compressed-manifest candidate and
page widths 64, 256, 1024, at each supplied --optimize-blocks target (or
just the chosen/default block target). All retain the same indexed flag
and codec profile. The result reports the selected revision and page_rows.
Native JSON packing compares the SHA-256 of parsed source record bytes
with the SHA-256 of every decoded record, in order, before publication.
It preserves individual record identity, not original JSON whitespace.
The search needs additional time and temporary disk space. A failed
candidate aborts the search without publishing partial output.


## v0.20 adaptive blocks

WriterOptions::adaptive_blocks enables bounded record-aligned subdivision.
The optimize_json API accepts compare_segments to compare fixed/adaptive
whole files. CLI flags are --adaptive-blocks and --optimize-segments.
See [SEGMENTATION.md](../docs/SEGMENTATION.md). No wire changes.


## v0.21 higher-order context model

Native codec 20 supports local range-coded context substreams in binary
columns and IEEE residual planes. v20-absolute preserves the preceding
codec search. See [CONTEXT.md](../docs/CONTEXT.md) for exact integer
probabilities, state limits and compatibility. No new dependencies.


## v0.22 raw LZMA2

Codecs 21 and 22 use liblzma's raw LZMA2 stream API, inferred dictionary
sizes and strict stream termination. No additional library is required.
Use v21-absolute to restrict the search to the previous codec candidates.
See [RAW_LZMA.md](../docs/RAW_LZMA.md).


## v0.23 patched residuals

Native codec 23 extends fixed-point and IEEE residual methods with
per-chunk low-bit packing and explicit high-part exceptions. The cost
histogram evaluates all widths 0..64. Use v22-absolute to retain the
previous codec set. See [PATCHED.md](../docs/PATCHED.md).


## v0.24 compact directory

Codec 24 uses one-byte column descriptors and inferred lengths to reduce
header overhead. Numeric and entropy substreams are unchanged. The native
encoder reframes existing candidates without recompressing their streams.
See [COMPACT_DIRECTORY.md](../docs/COMPACT_DIRECTORY.md).


The native JSON validator uses a bounded exact lexical fallback when an
older RapidJSON reports a number-too-big error in numbers-as-strings mode.
Numbers are validated as JSON tokens and never converted to binary64;
UTF-8/string validation, duplicate keys, depth and node limits remain
checked. Temporal arithmetic and integer schema fields retain their own
resource and representability checks.


## v0.25 — experimental compact physical blocks

Revision 4 retains the paged directory and full SHA-256 but replaces the
52-byte BLK1 header by a 35..40 byte header. The payload length follows
from block offsets. Python and native pack support --compact-blocks;
--optimize-headers compares complete paged layouts. Python reframe
converts between revisions 3/4 without recompressing notes. Defaults
remain unchanged. See [compact framing specification](../docs/COMPACT_BLOCKS.md).


## v0.26 — multi-field context prediction

Codec 25 conditions numeric predictors on the current lane, optional
exact suffix and optional previous lane. It preserves all existing
record and integrity semantics. Absolute adds sixteen candidate modes;
v25-absolute excludes the new ID. See [multi-field specification](../docs/MULTIFIELD.md). Synthetic compression tests do not close real-chart or scale gates.


## v0.27 — shared preset models

Codec 26 adds eight immutable rANS models to the compact column
directory. Blocks remain independently decodable, with no external
model table or prior-block state. Absolute compares the new candidate;
v26-absolute retains the previous codec set. See [PRESET.md](../docs/PRESET.md). Archive-trained models, real charts, extreme-scale and security gates remain open.


## v0.28 — archive-trained statistical models

Experimental revision 5 and codec 27 store a shared bank of five
trained rANS frequency tables in the authenticated root. Python
train_models.py compares the entire candidate against its revision 4
source. The native reader supports independent block decoding using
the bank; native training/writing remains outstanding. See [TRAINED.md](../docs/TRAINED.md). No change to prior codecs or default writers.


## Revision 6 section metadata reader

The native Reader supports section-paged archives generated by Python.
Use section-page to retrieve one exact JSON page; inspect includes section
count and page dimensions. Full validation checks unused section pages.
Native writing is not yet supported. See [SECTION_PAGES.md](../docs/SECTION_PAGES.md).


## v0.29.2 — native section metadata writing

Native pack now accepts --section-rows to write revision 6 incrementally.
It verifies the exact section page sequence and ordered individual note
records before publishing. See [SECTION_PAGES.md](../docs/SECTION_PAGES.md). Combining trained models with section paging remains outstanding; no new revision or codec is introduced.


## v0.30 — combined section paging and trained models

Experimental revision 7 combines the existing section pages and shared
trained model bank. Python train_models.py accepts revision 6 sources
and selects by complete file size. Native reading and Python global
section/training search are supported. Native training remains pending.
See [COMBINED.md](../docs/COMBINED.md). No new codec or change to earlier revisions.

## Direct trained layouts (v0.31)

`ghx-native pack chart.json best.ghx --train-models --section-rows 128 --profile absolute --workers 4`
compares validated revision 6 and 7 files. Omit section rows to compare 4/5.
`--force-trained` forces the trained candidate. See [combined layout](../docs/COMBINED.md).

`ghx-native train base.ghx optimized.ghx [--force] [--max-notes N]`
trains existing revision 4/6 files directly without JSON reconstruction.

## Global trained search (v0.32)

Combine `--optimize-blocks`, `--optimize-layouts`, `--optimize-headers`,
`--optimize-segments`, `--section-targets 64 256`, and `--train-models`
for complete archive comparison. See [the combined layout documentation](../docs/COMBINED.md).

## Persistent temporal hierarchy (v0.33)

Use `ghx-native build-hierarchy chart.ghx chart.ghxi` for indexed paged GHX.
`verify-hierarchy` validates the pair. `hierarchy-range` and `hierarchy-overlap`
require `--trusted-index` and can report selective traversal with `--stats`.
See [GHXI specification](../docs/HIERARCHY.md).

## Integrated hierarchy (v0.34)

`embed-hierarchy`, `verify-embedded`, `embedded-range`, `embedded-overlap`
and `extract-hierarchy` support the optional GHXH envelope. The GHX prefix
is unmodified. See [HIERARCHY.md](../docs/HIERARCHY.md) for Python parity.

## Selective editor (v0.35)

`ghx-native edit source.ghx target.ghx plan.json`
selectively recompresses affected blocks across all seven revisions.
See [NATIVE_EDIT.md](../docs/NATIVE_EDIT.md) for plan and validation semantics.

### Revision 8

`ghx-native reframe-groups source.ghx target.ghx --widths 16 64 256` compares complete validated archives without recompressing notes. `--widths 0 --force` converts back to the base layout. See [GROUPED_DIRECTORY.md](../docs/GROUPED_DIRECTORY.md).

### Parallel validation (development)

`ghx-native validate chart.ghx --workers 4 --validation-buffer-mib 64 --max-notes N` and `records` accept the same opt-in controls. See [parallel validation](../docs/PARALLEL_VALIDATION.md) for buffer accounting and ordered callbacks.
