# Automatic GHX1 packing and playback

Use a fresh destination. Pick the installed implementation and run one command.

```sh
ghx-native pack song.json song.ghx
```

The Python equivalent is `python ghx.py pack song.json song.ghx`. Install `requirements-codecs.txt` for Zstandard support. The Python encoder can fall back to DEFLATE without that package. Python readers need the package to decode files containing Zstandard streams, including nested streams.

Validate the archive with `ghx-native validate song.ghx` and compare the notes and metadata with `python ghx.py verify song.ghx --against song.json`. Use `python validate_ghx.py song.ghx` for an independent decode. The ordinary GHX1 contract preserves JSON values, order and duplicates. Whitespace, escaping and numeric spellings may differ from the input. Each decoded record contains one section number and one note array. Compression adds no multiplicity, note repetition command or generator.

## How a block is selected

The normal pack command targets GHX1 revision 2 with a 2 MiB raw block size. For an exceptional decimal outside the exact index bounds, ordinary flat CLI packing falls back to revision 1. This preserves the note and permits sequential reading. Explicit `--indexed` requires representable bounds and fails cleanly if unavailable. Advanced native paged layouts such as `--page-rows` retain their original opt-in `--indexed` flag. Exact temporal bounds include positive sustain endpoints. Every physical block retains its SHA-256 digest. The writer compares plain and DEFLATE-compressed manifest sizes including the length prefix. The result remains seekable and editable. Existing profile arguments are accepted for older scripts, comparisons and explicit layout control.

- Compare stored bytes, direct Zstandard and predictive columns. Small blocks also compete with DEFLATE and raw LZMA2. Highly compressible direct streams can bypass the column search.
- For less predictable data, try a compact directory with independently coded fields. Short columns compete across fixed-width and byte-plane representations with four prediction orders. Short timestamp streams can also isolate exceptional residuals. Long columns use timestamp deltas and lane XOR. Holds can use either raw scaled values or XOR, so an isolated sustain can cost just one nonzero residual. The binary search is capped at 2 MiB and 131,072 rows. It retains a close Zstandard winner to limit reconstruction cost.
- For compact columns, compare byte rANS on short streams and on larger streams whose best packet still exceeds one eighth of the input. Try DEFLATE on sparse streams between 1/128 and 1/8 of the input size after Zstandard. Also test bzip2 on longer sparse streams and rANS on constant columns. Cap these additional trials at 256 KiB. Without Python Zstandard, DEFLATE is the primary compressor across the full supported column range. The existing nested decoder IDs and wire layout stay unchanged.
- Count all framing before selection. Prefer direct bytes if the column packet saves at most 2% of its own size, rounded down to whole bytes. Decode the winner and check its exact ordered bytes. The two writers can choose different streams across library versions.
- For 32 KiB to 2 MiB blocks with a candidate at most 1/512 of the raw size, also try the existing joint record dictionary (ID 35) with up to 256 entries and DEFLATE. Each original row stores an individual ordered index, at least one bit even for a single distinct value, before ordinary compression. No record can count more than once.
- The automatic path emits only existing outer IDs 0, 1, 4, 7, 8, 21, 24 and 35. The historical exhaustive experiments, sequential GHCM and strict GHXS transports remain separate. They can beat the playable format on size. Renaming one of those files does not convert it to GHX1.

## Metadata compatibility

The default flat writer compares the complete stored manifest sizes of plain GHXE, ordinary zlib GHXZ and, for manifests up to 1 MiB, preset zlib GHXD. GHXD wins only on a strict size improvement. Historical named profiles retain their previous envelopes. The GHX1 revision, index, checksums and block offsets are unchanged. Paged root envelopes are unaffected.

GHXD is a new four-byte footer tag for revisions 1 and 2. Like GHXZ, its payload begins with a little-endian 32-bit expanded length. One complete zlib stream follows, with FDICT set. Its DICTID is the big-endian Adler-32 `e8a87169` of the 352 ASCII bytes below, excluding the line ending. The footer SHA-256 covers the entire stored payload. The preset is part of the format and must stay byte-identical across implementations.

```json
{"chart":{"song":{"song":"","bpm":120,"speed":1,"player1":"","player2":"","gfVersion":"","stage":"","needsVoices":true,"notes":[{"sectionNotes":[],"mustHitSection":false,"gfSection":false,"altAnim":false,"changeBPM":false,"bpm":120,"sectionBeats":4,"lengthInSteps":16,"typeOfSection":0}],"events":[]}},"blocks":[8],"notes":0,"temporal":[["0","0","0"]]}
```

Both readers and the independent validator enforce stored and expanded limits, exact stream termination and the appropriate dictionary flag. Native parsing can share validation of identical flat section headers while charging the original JSON node count for every occurrence. The complete JSON is retained for export. Unsupported shapes use the normal parser.

Older readers reject GHXD. Use the updated tools to make a GHXE/GHXZ copy, or add `--plain` to force GHXE. This operation validates both files and copies the original note blocks unchanged. The receiving reader still needs the block codecs used by the chart.

```sh
python ghx.py inspect song.ghx
python ghx.py metadata song.ghx compatible.ghx
python validate_ghx.py compatible.ghx
```

## Repeated time queries

Keep a single `ghx::TemporalReader` alive for the song. Default opening recomputes bounds from all records. For revision 2, opening also retains the verified prefix that fits in the LRU cache. The first block that would displace that prefix stops retention. The rest of the archive is still checked. Trusted opening skips this warm-up. Queries and prefetch populate missing entries. Each retained block can store minimum and maximum start times, maximum end time and byte offsets for groups of up to 128 records. A prefix maximum over endpoints supports binary search even with crossing sustains. Only groups whose minimum times are ordered can stop at the upper time bound. Each matching occurrence still goes through its own ordered callback.

Concurrent requests for the same block share the result of one in-flight load. The cache retains an owning reference to the immutable validated bytes, avoiding a second per-note copy. Visitors run outside the cache lock. Exact integer sustain addition has a short path for nonnegative operands of up to 18 digits each. Other values use the general decimal path. The cache budget includes group storage and decimal digit capacities. If summaries do not fit, the same exact query scans the cached block. Disabling the cache also disables the summaries. This adds zero bytes to the archive. Full validation remains linear. A query may need to scan every group, particularly with disordered timestamps or long overlapping holds. The normal 10-million-note processing budget can be raised explicitly for trusted inputs. These tests do not establish feasibility at quintillion scale.

## Comparing automatic playback with historical profiles

For a baseline, build commit `5d756a6` and give the older profiles identical indexing, compressed metadata and block targets. Compile the current [window benchmark](../native/tests/window_benchmark.cpp) against each build separately. Use fresh output names and the same JSON input.

```sh
old/ghx-native pack chart.json fast.ghx --profile fast --indexed --compressed-manifest --block-size 2097152
old/ghx-native pack chart.json absolute.ghx --profile absolute --indexed --compressed-manifest --block-size 2097152
new/ghx-native pack chart.json auto.ghx
python ghx.py verify auto.ghx --against chart.json
old/window-benchmark fast.ghx 0
new/window-benchmark auto.ghx 0
```

Use the start of a nonempty 100 ms window in place of 0. Check that the first and combined match counts agree. Each benchmark process reports the median of seven fresh readers, including the end-to-end time from verified opening through the first query. Subsequent windows reuse each reader. These are application-level opens with the OS file cache available. A full record scan and an indexed open measure different work. Neither includes packing.

Across 14 small chart exports with 5,018 notes, the complete archives took 45,767 bytes with historical fast, 16,632 bytes with historical absolute and 14,998 bytes with automatic. These results are specific to the sample. The bounded search can miss a stronger exhaustive candidate, and pack time can exceed fast. Always compare both complete sizes and timings on the target charts.

## Earlier measurements

The native comparison below uses the automatic pack command at commit `74f92fb` and after the column and reader changes. Each build read its own output. These are medians from seven runs per input, alternating which build went first. The Linux C++17 binaries were compiled with GCC `-O3` on a shared machine. Each synthetic input has 300,000 individual notes. See the [fixture recipe](#reproduce-the-synthetic-inputs) below.

| Input | Archive bytes, before → after | Verified open (ms) | First query (ms) | Warm query (µs) | Charged cache bytes |
|---|---:|---:|---:|---:|---:|
| Irregular | 557,847 → 552,821 | 143.23 → 97.12 | 52.87 → 37.65 | 24.92 → 11.38 | 4,096,402 → 2,261,405 |
| Chords | 184,619 → 178,946 | 116.27 → 94.86 | 45.14 → 32.45 | 16.94 → 11.63 | 4,097,254 → 2,262,260 |
| Regular | 693 → 693 | 143.03 → 71.00 | 148.47 → 69.11 | 81.11 → 57.90 | 10,330,581 → 6,452,604 |

The complete record scan took 63.44 → 61.39 ms for irregular input, 58.18 → 57.96 ms for chords and 75.75 → 36.00 ms for regular input. The first two scan differences are small relative to run-to-run variation. There were 122, 80 and 1,374 matching notes respectively across 32 windows in both builds. Opening, first query and the median of the next 31 queries were timed separately. Cache charges exclude decoder scratch space and other process memory.

For the 14 small chart exports the total fell from 17,311 to 17,255 bytes. Additional compression trials can cost encoding time. Results depend on the input and system load. The earlier series below used different runs and should only be compared within that series.

## Initial automatic release

Local Linux C++17 build with GCC `-O3`, using commit `f4ab8f3` for the baseline reader and writer. Sizes below include the entire archive. The comparison uses the previous indexed `balanced` with compressed manifests and 1 MiB blocks, and the automatic defaults. The small-chart corpus is 14 chart exports, 5,018 notes and 271,983 JSON bytes.

| Input | Previous indexed balanced | Automatic |
|---|---:|---:|
| 14 charts combined | 20,677 B | 17,311 B |
| 300,000 irregular notes | 633,900 B | 557,847 B |
| 300,000 chord notes | 194,189 B | 184,619 B |
| 300,000 regular notes | 1,143 B | 693 B |

On the 14 charts the earlier unindexed default with plain metadata took 156,616 bytes. Indexed `absolute` took 16,632 bytes. The separate GHXS v10 transport took 8,231 bytes. Automatic trades some density for faster reading and bounded encoder search. The regular example has extraordinary redundancy and is unsuitable for projecting arbitrary sizes.

The two readers below opened the **same 693-byte automatic file**. Each result is the median across three alternating runs on a shared CPU. The record scan samples seven fresh readers per run. It checks hashes, framing, shape and global order. Verified opening additionally checks temporal bounds. Query timings exclude opening. The first query loads the blocks, then 31 queries reuse the same reader. The total was 1,374 matching notes in both builds.

| Operation | Baseline | Updated |
|---|---:|---:|
| Record scan | 69.35 ms | 48.45 ms |
| Verified temporal open | 122.55 ms | 92.10 ms |
| First 100 ms query | 122.58 ms | 101.30 ms |
| Median subsequent 100 ms query | 41.97 ms | 0.085 ms |
| Charged cache | 9,830,880 B | 10,330,581 B |

Results vary with hardware, CPU load and data. For an independent Python size and throughput comparison on your own source, use `python benchmark.py song.json --profiles auto balanced absolute`. All three use the same block target and indexed metadata for this comparison. Historical exhaustive encoding can take a long time.

### Reproduce the synthetic inputs

The test fixture writes every occurrence separately. It is not part of the decoder.

```python
import json
import random

rng = random.Random(437)
for kind in ("noisy", "chords", "speed-varied"):
    rows = []
    t = 0
    for i in range(300000):
        if kind == "noisy":
            t += rng.randrange(50)
            rows.append([t, rng.randrange(8), rng.randrange(40)])
        elif kind == "chords":
            if i % 4 == 0:
                t += rng.choice([62, 125, 125, 250])
            rows.append([t, rng.randrange(8), rng.choice([0, 0, 0, 125])])
        else:
            j = i % 100000
            rows.append([j * 7, j % 8, 0])
    song = {"bpm": 120, "notes": [{"sectionNotes": rows}]}
    if kind != "speed-varied":
        song = {"song": kind, **song}
    with open(kind + ".json", "w", encoding="utf-8") as f:
        json.dump({"song": song}, f, separators=(",", ":"))
```

After building the [native library](../native/README.md), compile the same benchmark source against each checkout's own headers and static library. On Linux run the following commands at each repository root with its own `ghx-native` on the path. For the current comparison repeat with `chords.json` and `noisy.json` and fresh output names.

```sh
ghx-native pack speed-varied.json regular.ghx
ghx-native pack speed-varied.json old-settings.ghx --profile balanced --indexed --compressed-manifest
g++ -std=c++17 -O3 -Inative/include native/tests/window_benchmark.cpp build/native/libghx_native.a -lz -lzstd -lbz2 -llzma -lcrypto -pthread -o window-benchmark
./window-benchmark regular.ghx
```

Without the optional start argument the benchmark uses starts in `[350000 + 1000i, 350100 + 1000i)` for i from 0 to 31, in chart time units. The cache remains live for all windows. Reopening a CLI process for every query discards it.
