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
- For less predictable data, try a compact directory with independently coded fields. Short columns compete across fixed-width and byte-plane representations with four prediction orders. Short timestamp streams can also isolate exceptional residuals. Long columns use timestamp deltas and lane XOR. Holds can use either raw scaled values or XOR, so an isolated sustain can cost just one nonzero residual. The binary column search is capped at 2 MiB and 131,072 rows. It retains a close Zstandard winner to limit reconstruction cost.
- For compact columns, compare byte rANS on short streams and on larger streams whose best packet still exceeds one eighth of the input. Try DEFLATE on sparse streams between 1/128 and 1/8 of the input size after Zstandard. Also test bzip2 on longer sparse streams and rANS on constant columns. Cap these additional trials at 256 KiB. Without Python Zstandard, DEFLATE is the primary compressor across the full supported column range. The existing nested decoder IDs and wire layout stay unchanged.
- For more than 4,096 rows, try an additional packed stream when the residuals after the first fit in one byte and 8 occurs more often than 1. A one-byte plane has a marker of 1 every 128 rows. A packed eight-bit chunk has a marker of 8. This allows the entropy coder to reuse a frequent symbol. A large initial timestamp gets a wider, byte-aligned first chunk. Both representations already exist in ID 24. When raw LZMA2 wins a short column of 96 bytes through 16 KiB, also compare its extreme preset.
- For a winning Zstandard timestamp stream over 16 KiB through 512 KiB, try level 19 if the packet is at least 1,024 bytes and smaller than one third of the input. If the input is at least 64 KiB and the packet still takes at least 4,096 bytes, also try raw LZMA2 extreme. Switch only if its size plus a 5% margin rounded down beats Zstandard. This search runs once per eligible timestamp column. For a winning ID 8 packet of at least 512 bytes below one eighth of the filtered input, try level 19 on filtered inputs over 16 KiB through 1 MiB. See [measurements on the mod list](MOD_CHARTS.md).
- For the winning lane representation in ID 24, try Zstandard level 22 once if the packet is already compressed and at least 32 bytes long. The input may be up to 16 KiB, or up to 256 KiB when the packet is smaller than the input size divided by 16 and rounded down. Keep only a strict improvement. The representation, row count and lane order stay fixed.
- Decide whether to run the whole-column ID 8 level-19 trial using the directory size **before** the lane refinement, including the stored length varint. This preserves the existing search budget when a slightly smaller lane changes the winner. Compare the refined directory with the resulting packet. For more than 4,096 rows against a codec other than ID 21, the directory must still win with a 5% margin rounded down.
- Count all framing before selection. Prefer direct bytes if the column packet saves at most 2% of its own size, rounded down to whole bytes. Decode the winner and check its exact ordered bytes. The two writers can choose different streams across library versions.
- For 32 KiB to 2 MiB blocks with a candidate at most 1/512 of the raw size, also try the existing joint record dictionary (ID 35) with up to 256 entries and DEFLATE. Each original row stores an individual ordered index, at least one bit even for a single distinct value, before ordinary compression. No record can count more than once.
- Once ID 24 wins and decodes exactly, try aligning fractional timestamps that admit an exact fixed-point representation. With up to 4,096 rows, require Zstandard support and a selected timestamp packet of at least 128 bytes compressed with DEFLATE, Zstandard or raw LZMA2. Even an ordinary timestamp column can qualify because the trial uses the original decimal tokens. Above 4,096 rows, require a packet of at least 1,024 bytes stored with Zstandard or raw LZMA2. The selected stream must already use fixed point except in the single-block case below. See [measurements for short blocks](MOD_CHARTS.md#short-fractional-timestamp-blocks).
- Pack one zigzag-encoded delta per row with the existing method 0. Use the smallest whole-byte width that fits all deltas after the first 128 rows. The first chunk can be wider to fit the initial timestamp. If there is only one chunk, size it from its actual rows. Skip shared widths below two bytes and streams over 1 MiB including headers. Matching bytes can then stay aligned across chunks.
- Below 64 KiB of aligned bytes, try Zstandard level 19. If any chunk can shrink, also try Zstandard with the smallest whole-byte width for each group of up to 128 rows. Even an all-zero group stores one byte per delta. An isolated gap then affects only its own group. Compare complete directories including length fields and keep the shared width on a tie. See [short streams with isolated gaps](MOD_CHARTS.md#short-aligned-timestamps-with-isolated-gaps).
- When the automatic flat writer finishes with all records in its first fixed block and a compressed manifest, it can compare additional short Zstandard layouts. No later offset or adjacent packet can change. If the shared layout fits below 64 KiB, an ordinary timestamp column can qualify even above 4,096 rows. If the first chunk is wider, also try keeping its width throughout the stream, provided this layout still fits strictly below 64 KiB including all scale and width bytes. Test this layout last, so a tie keeps the earlier choice. Both extensions require Zstandard. See [single-block measurements](MOD_CHARTS.md#timestamp-strides-in-single-block-files).
- At or above 64 KiB, try only the shared layout with raw LZMA2 extreme. Without Zstandard, Python uses that same trial for blocks above 4,096 rows and skips alignment on shorter blocks. Preserve the common factor, original decimal scales and the other four streams. The complete replacement directory must be smaller, with an additional margin of 5% of its size rounded down for LZMA2. Decode the winner and check every record against the input. The reader checks the extent of each whole-byte chunk once and reads each little-endian value directly. Other widths retain bit unpacking and padding checks. See [measurements and costs](MOD_CHARTS.md#byte-aligned-fractional-timestamps).
- Once ID 8 has beaten the directory, direct bytes and the record dictionary, verify the winning packet and try Zstandard level 22 on its filtered bytes. The trial requires more than 16 KiB and at most 1 MiB of filtered input. The packet including its four-byte length prefix must be at least 256 bytes and smaller than the filtered length divided by 32, rounded down. This keeps the earlier search budgets and direct-byte preference intact.
- If that trial saves strictly between zero and 1/64 of a packet of at least 512 bytes, try longer matches once. Use the same level with `btopt`, search log 7 and target length 4,096. Keep the standard frame on a tie. Decode the shorter frame and compare every filtered byte before accepting it. The offset comparison still uses the original packet from before both trials. See [measurements and costs](MOD_CHARTS.md#long-matches-and-tap-decoding).
- The automatic path emits only existing outer IDs 0, 1, 4, 7, 8, 21, 24 and 35. The historical exhaustive experiments, sequential GHCM and strict GHXS transports remain separate. They can beat the playable format on size. Renaming one of those files does not convert it to GHX1.

## Counting the compressed offsets

A one-byte reduction in a block can cost two bytes in the compressed manifest because later offsets change. For ordinary fixed-block automatic packing with a compressed flat manifest, compare the complete file with and without the ID 8 level-22 and ID 24 timestamp refinements **before the last block**. Use the same envelope search on each eligible offset table. Count the stored blocks and manifest together.

When both refinements move later offsets, also price the layout that keeps the ID 8 improvements and restores the original encoding of the ID 24 timestamp streams. This preserves the option available before timestamp alignment. The third layout must beat the smaller complete file from the first two trials. The writer copies the matching offset prefix only when the two kinds of savings first coexist. Each subsequent offset equals its fully refined value plus the cumulative ID 24 savings up to that point. Skip an alternative if its extra packet bytes already cover the current budget or its manifest exceeds the configured limit. See the [mixed example](MOD_CHARTS.md#mixed-id-8-and-id-24-offsets).

When both short and long ID 24 refinements move offsets, price one more layout that restores only the short timestamp packets. It retains the ID 8 and long timestamp savings available before short blocks qualified. Until both sizes have moved offsets, its prefix matches the fully refined table if a long block changed first, or the ID 8-only table if a short block changed first. After that, add back just the cumulative short timestamp savings. This layout must also win outright.

The manifest records block starts, so shortening the last packet moves no entry. The footer stores the manifest position in a fixed-width field. Each layout can therefore use the best verified final packet independently of earlier refinements. There is one playback exception. When the last two original packets have the same codec and row count and match exactly, choose their representation together so the native reader can reuse the decoded bytes. Count any extra bytes in that final packet when comparing layouts. The writer still stores two complete frames.

For each eligible layout, the automatic writer also tries fixed-point decimals in the generated temporal index. For example, `14e2` and `1400` have equal widths but may compress differently alongside the song metadata. Each minimum, maximum and sustain endpoint keeps its exact value. The writer checks the required width before expanding an exponent and keeps the original token if fixed point would be longer. It never rewrites a source field or a note.

Only compressed flat manifests up to 1 MiB before compression qualify. The comma-separated triples inside the original temporal array must fit in 64 KiB. If the spelling changes, repeat the [envelope search](#metadata-compatibility) once for that layout. Allow space for the alternate index, a temporary manifest and compression buffers. On equal complete sizes, prefer the existing spelling. With that preference resolved, keep the refined layout if an independent final saving used to break the tie and the original layout otherwise. See the [measurements and offset example](MOD_CHARTS.md#exact-decimal-time-bounds).

The writer reads the source once and writes the common prefix once. From the first difference through the penultimate frame it stages the packets in one temporary stream. Each entry holds a four-byte alternative length, the complete refined frame and, only if different, the original payload. A zero length means every layout uses the same frame at this position. Each layout has its own byte count for computing offsets. During replay the writer substitutes the original length and payload if needed. The extra length field never enters the GHX1 file.

The stream spills to one temporary file above 2 MiB. Allow space for the staged bytes, up to three extra offset tables and temporary manifests. The native writer holds the newest encoded frame and its optional alternative in memory until a successor arrives or packing finishes. Python knows when it flushes the last block and retains the preceding candidate packet for the equality check. Both writers emit the winning suffix, one final frame and the matching manifest. Every record remains explicit.

The earlier blocks are compared in groups by codec and, for ID 24, by row count up to or above 4,096. Searching every subset would take exponentially many comparisons. Packet-only callers, adaptive splits, paged directories and checkpoint replay do not perform this flat-file comparison. See the [offset counterexample](MOD_CHARTS.md#counting-offset-changes), [final-frame measurements](MOD_CHARTS.md#keeping-the-final-frame) and [temporary storage costs](MOD_CHARTS.md#one-temporary-stream-for-both-layouts).

## Metadata compatibility

The default flat writer compares the complete stored manifest sizes of plain GHXE, ordinary zlib GHXZ and, for manifests up to 1 MiB, preset zlib GHXD. GHXD wins only on a strict size improvement. Historical named profiles retain their previous envelopes. The GHX1 revision, index, checksums and block offsets are unchanged. Paged root envelopes are unaffected.

When the first GHXD candidate including its length prefix takes at most one eighth of the original bytes, both automatic writers can try one more level-9 stream. Repeated section headers have different symbol frequencies from the song fields and the index. Two `Z_BLOCK` flushes let DEFLATE choose separate codes while retaining its match history. The first boundary follows the comma in the first `},{` after `"notes":[`. The second follows the brace in the next `}]`. These are byte patterns only. If either is missing or the span between them is under 2 KiB, the trial is skipped. A match in a string or nested object can affect the compressed size but never changes the input bytes. Ties keep the previous stream. See the [complete archive measurements](MOD_CHARTS.md#section-headers-in-the-ghxd-manifest).

GHXD is a four-byte footer tag for revisions 1 and 2. Like GHXZ, its payload begins with a little-endian 32-bit expanded length. One complete zlib stream follows, with FDICT set. Its DICTID is the big-endian Adler-32 `e8a87169` of the 352 ASCII bytes below, excluding the line ending. The footer SHA-256 covers the entire stored payload. The preset is part of the format and must stay byte-identical across implementations.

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

When restoring ordinary predictive columns, the native decoder checks for two explicit scale-zero tokens together. A one-byte lane difference must resolve to a digit from 0 to 9 and the hold must be encoded as zero. Only then does it consume both tokens and update the lane history. Otherwise the general predictors read from the same positions. Each row still consumes its own section, timestamp and suffix. Cross-column predictors and the on-disk format are unchanged.

Keep a single `ghx::TemporalReader` alive for the song. Default opening recomputes bounds from all records. For revision 2, opening also retains the verified prefix that fits in the LRU cache. The first block that would displace that prefix stops retention. The rest of the archive is still checked. Trusted opening skips this warm-up. Queries and prefetch populate missing entries. Each retained block can store minimum and maximum start times, maximum end time and byte offsets for groups of up to 128 records. A prefix maximum over endpoints supports binary search even with crossing sustains. Only groups whose minimum times are ordered can stop at the upper time bound. Each matching occurrence still goes through its own ordered callback.

Concurrent requests for the same block share the result of one in-flight load. The cache retains an owning reference to the immutable validated bytes, avoiding a second per-note copy. Visitors run outside the cache lock. Exact integer sustain addition has a short path for nonnegative operands of up to 18 digits each. Other values use the general decimal path. The cache budget includes group storage and decimal digit capacities. If summaries do not fit, the same exact query scans the cached block. Disabling the cache also disables the summaries. This adds zero bytes to the archive. Full validation remains linear. A query may need to scan every group, particularly with disordered timestamps or long overlapping holds. The normal 10-million-note processing budget can be raised explicitly for trusted inputs. These tests do not establish feasibility at quintillion scale.

An exact comparison of two adjacent complete groups can reuse their temporal extrema and relative byte offsets. Count-only queries can use a whole group's verified row count, or reuse the partial count of an identical group in that same query. Ordered callbacks still run once per matching physical record. For dictionary blocks, the reader checks framing, section order and membership for every row and shares JSON validation only across byte-identical notes within the same validated block.

The native reader recognizes an exact fourth field of `null` or a single digit in compact notes. Other extended values still pass through the general parser. For taps with zero duration and short nonnegative fixed-point timestamps, a group can retain just the lowest and highest tokens until final decimal normalization. For integer window endpoints, `a <= t < b` is equivalent to `a <= floor(t) < b`. This shortcut applies only to starts queries. Exponents, negatives, long tokens and fractional window endpoints keep the general exact comparison.

For ordinary predictive columns the native decoder can establish the JSON shape during reconstruction. It checks every numeric coefficient, requires an integer lane and accepts only empty, `,null` or `,0` suffixes on this path. A timestamp reconstructed by the binary fixed-point decoder also has a known numeric spelling. Any unverified literal or other suffix restores JSON validation for the entire block. The indication exists only inside one outer decode. The reader still checks hashes, record framing, counts, section membership and ordering. The existing section-zero integer path can check framing during reconstruction.

## Looking up individual notes

Ordinals count physical records from zero, across sections and blocks. Their order is independent of timestamps. Fetch several ordinals in one verified open, including duplicates, with the native CLI.

```sh
ghx-native note song.ghx 7 0 7 2 > selected.bin
```

The output contains the requested records in request order. Each has a little-endian 32-bit section and 32-bit JSON byte length followed by the exact decoded note array, as in `records`. Discard output on error. Use a single live reader in a player or editor.

```cpp
ghx::TemporalReader reader("song.ghx");
if (reader.has_ordinal_index() && reader.notes() > 7) {
    reader.visit_note(7, [](const ghx::NoteRecord& note) {
        // Use note.section and note.json here. Copy the view to keep it.
    });
}
```

- Full verification checks all records before publishing this directory. The reader reserves space from the unused part of `StreamingOptions::index_bytes`. Temporal bounds take priority. `stats().ordinal_index_bytes` reports the directory allocation. Empty charts, unverified opens and insufficient budgets leave it unavailable. `visit_note` rejects unavailable lookups, invalid ordinals and empty visitors.
- An anchor every 128 physical notes selects a starting block. Each block contains at least one note, so the lookup crosses at most 127 block boundaries using in-memory counts. Each block has a direct cache slot. The cache keeps offsets every eight rows inside its 128-row summaries. With the block and its summaries resident, locating the note costs **O(1)** in the total chart length, with at most seven preceding record lengths to read. Up to eight notes need no samples.
- For a single block of 9 through 128 notes the reader adds samples when the cache budget permits. In a multi-block revision 2 archive it waits until verified opening has retained every block and built the ordinal directory. It then uses spare cache space for short blocks, reusing verified time bounds and reading just the record lengths to locate samples. This preserves the resident block set. On a partial warm-up, after eviction or when a summary does not fit, a short block can require up to 127 preceding lengths. See [measurements for multi-block charts](MOD_CHARTS.md#short-blocks-in-resident-multi-block-charts).
- A cold lookup can read and validate one entire block. Without enough cache space for summaries, the reader scans the selected block from its start. The limit on decoded block size remains 8 MiB. Copying a note costs time proportional to its length. Record validation and enumeration are linear in the data processed. A flat temporal index also sorts the block bounds in O(B log B) for B blocks. A general time range can still cover the whole chart. The directory adds no on-disk bytes.

To time resident lookups separately, use a revision 2 chart small enough to fit in the default cache. The standalone benchmark checks one callback and one cache hit per request. It reports the median of seven batches of 100,000 deterministic pseudorandom ordinals. The timed visitor consumes the JSON length and does no output.

```sh
g++ -std=c++17 -O3 -Inative/include native/tests/ordinal_benchmark.cpp build/native/libghx_native.a -lz -lzstd -lbz2 -llzma -lcrypto -pthread -o ordinal-benchmark
./ordinal-benchmark noisy.ghx
```

## Automatic before and after the ordinal index

We rebuilt the native CLI and window benchmark at `a9fa226` and with these changes using GCC 14.2, C++17 and `-O3` on shared Linux. We packed the same 22 charts with both automatic writers. The previous native reader accepted every new archive. The independent Python validator and source comparison also passed for every chart. Five files shrank and 17 stayed the same size. Two separate builds of each archive set produced identical bytes on this machine.

Times below sum per-chart medians across five benchmark processes per build with alternating launch order. Each process measured seven fresh opens with the OS cache available. The first 100 ms window starts at the floor of the first physical note's timestamp. The 450,088 first-window matches and the subsequent window counts agreed across builds. The scan column times `Reader::visit_all()` with no visitor. The first-window column includes verified opening and a count-only query. Neither measures rendering or copying every result to an application.

| Input | Archive bytes, before → after | Open to first window (ms) | Record scan (ms) |
|---|---:|---:|---:|
| 14 exports | 14,998 → 14,975 | 4.17 → 4.01 | 2.38 → 2.44 |
| 3 synthetic charts of 2,048 notes | 5,238 → 5,238 | 0.80 → 0.81 | 0.53 → 0.50 |
| Chords | 162,799 → 162,727 | 67.56 → 65.74 | 46.45 → 47.24 |
| Irregular | 531,772 → 529,971 | 83.97 → 53.29 | 59.82 → 36.35 |
| Identical | 457 → 457 | 34.64 → 12.31 | 17.09 → 12.30 |
| Mixed | 845 → 845 | 112.36 → 15.69 | 18.65 → 13.04 |
| Regular | 636 → 636 | 49.63 → 49.15 | 29.80 → 29.81 |
| **22 charts, 1,511,162 notes** | **716,745 → 714,849** | **353.13 → 201.00** | **174.73 → 141.67** |

The five large cases each contain 300,000 records. Their warm ordinal lookups took 112–157 ns per note in the separate batch benchmark above. The ordinal directory used 18,800–18,816 bytes per large chart. Their cached summaries used about 150 kB more than before. The largest time gains came from repeated data. Nine small charts took longer to reach the first window. Thirteen scans took longer, including the chord chart. Timings depend on load. The extra packing trials can also increase encoding time. In a separate run under heavier load the first-window totals were 457.50 and 260.30 ms.

To repeat the comparison, use the two-build method below with `a9fa226` as the older checkout and run the default pack command on both builds. For the [large synthetic examples](#reproduce-the-synthetic-inputs), use the same generator and note arrays as the historical comparison.

## Comparing automatic playback with historical profiles

Use two fresh worktrees on Linux with the [native dependencies](../native/README.md#build) installed. Run these commands from the updated repository root. Compile **this revision's benchmark source twice** so that both binaries understand the optional window argument. Only the linked library and its headers change between builds.

```sh
old=$(mktemp -d)
git worktree add --detach "$old" 5d756a6
for tree in "$old" "$PWD"; do
    cmake -S "$tree/native" -B "$tree/build/native" -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF
    cmake --build "$tree/build/native" --target ghx-native
    g++ -std=c++17 -O3 -I"$tree/native/include" "$PWD/native/tests/window_benchmark.cpp" \
        "$tree/build/native/libghx_native.a" -lz -lzstd -lbz2 -llzma -lcrypto -pthread \
        -o "$tree/build/native/current-window-benchmark"
done
"$old/build/native/ghx-native" pack chart.json fast.ghx --profile fast --indexed --compressed-manifest --block-size 2097152
"$old/build/native/ghx-native" pack chart.json absolute.ghx --profile absolute --indexed --compressed-manifest --block-size 2097152
build/native/ghx-native pack chart.json auto.ghx
python ghx.py verify auto.ghx --against chart.json
"$old/build/native/current-window-benchmark" fast.ghx 0
build/native/current-window-benchmark auto.ghx 0
```

Use the start of a nonempty 100 ms window in place of 0. Check that the first and combined match counts agree. Each benchmark process reports the median of seven fresh readers, including the end-to-end time from verified opening through the first query. Subsequent windows reuse each reader. These are application-level opens with the OS file cache available. A full record scan and an indexed open measure different work. Neither includes packing.

### Historical measurements at a9fa226

Linux, GCC 14.2, C++17 and `-O3` on a shared machine. Both builds read their own archives. We alternated launch order across five benchmark processes per build and chart. The first window started at the floor of the first physical note's timestamp. Both builds returned the same counts, including 450,088 occurrences across all first windows. The table sums file sizes and per-chart medians of the five reported times. Each process timed seven fresh readers. The first-window column includes full verification.

| Input | Fast bytes | Absolute bytes | Auto bytes | Fast to first window (ms) | Auto to first window (ms) | Fast scan (ms) | Auto scan (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|
| 14 exports, 5,018 notes | 45,767 | 16,632 | 14,998 | 7.24 | 3.70 | 3.74 | 2.35 |
| 3 synthetic charts, 2,048 notes each | 25,775 | 5,412 | 5,238 | 2.80 | 0.75 | 0.75 | 0.45 |
| 300,000 chord notes | 1,213,237 | 165,077 | 162,799 | 113.43 | 59.09 | 43.42 | 42.68 |
| 300,000 irregular notes | 1,824,089 | 532,048 | 531,772 | 131.59 | 74.55 | 60.26 | 53.02 |
| 300,000 identical notes | 32,599 | 512 | 457 | 96.54 | 30.94 | 16.64 | 14.30 |
| 300,000 mixed notes | 55,650 | 899 | 845 | 277.14 | 106.54 | 19.77 | 17.17 |
| 300,000 regular notes | 1,002,661 | 637 | 636 | 129.42 | 41.69 | 32.82 | 23.91 |
| **22 charts, 1,511,162 notes** | **4,199,778** | **721,217** | **716,745** | **758.17** | **317.26** | **177.39** | **153.89** |

Automatic was smaller than absolute and reached the first window sooner than fast on each chart in this run. The file size margin ranged down to one byte. Full scans were faster on 21 charts. The Godshand Infernal export took 0.402 ms per scan versus 0.376 ms for fast. Timings vary with load, particularly for sub-millisecond scans. The bounded search can miss a stronger exhaustive candidate. Packing can take longer than fast. These observations apply to the measured charts and builds.

The [fixture recipe](#reproduce-the-synthetic-inputs) covers the large irregular, chord and regular cases. The identical case stores `[100,2,0]` 300,000 times. The mixed case stores 75,000 sets of four individual arrays in this order, preserving the displayed decimal spellings.

```json
[[100,2,0],[100,1,1.2,"Hurt Note"],[4.013,1,10],[-0.0012,0,1E+1]]
```

Both use the same outer song metadata as the regular example. These highly repetitive inputs illustrate an extreme case and cannot predict compression on unrelated charts.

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
