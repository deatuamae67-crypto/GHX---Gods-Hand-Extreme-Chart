# God's Hand mod charts

This offline benchmark compares the default native pack command and the corresponding readers across GHX revisions. The input is a sample from the [God's Hand pack list](https://github.com/deatuamae67-crypto/Gods-Hand-of-Principality-And-Demise/blob/58db429d2d290930c39a8050d0dd0829b1075843/modpacks/packs.txt) and its pinned [PulseForge revision](https://github.com/deatuamae67-crypto/Pulseforge-C--OSS/tree/9565eaf075b38664bb49502700ded1e09a5616c1/mods). No chart files are included here.

## Selection

Use the 14 plain folder entries. Drive-only and local packs are outside this sample. Look for JSON under a directory named `data` or `charts`, excluding `events.json`. Keep files from 146 through 6,000,000 bytes. This is a sampling limit for the available source files. It excludes small Git LFS pointers and very large files. It does not impose a new GHX limit.

Keep the first path in sorted order per source SHA-256, so aliases across packs only count once. Of 142 distinct eligible files, 139 contained valid, nonempty Psych charts. The backup `ingratiating-backup-easy-1.json` had no notes, `ridge.json` had trailing data and `smash.json` had an invalid note. The benchmark lists exclusions and fails on a pack or decode error for an accepted input.

The selected sources total 24,697,480 bytes and 575,525 individual notes. The corpus fingerprint is SHA-256 of the concatenated, sorted lowercase source SHA-256 strings with no separators.

```text
a689ea9548f306ce0285cf59f10a4f049ac4a3debcde242ae32489e9b98ee63d
```

The separate `--large` sample uses the same rules for 6,000,001 through 24,000,000 bytes. Of 18 distinct sources, one had a two-element note without a sustain. Both writers rejected it. The 17 valid inputs contain 231,272,042 bytes, 4,384,635 notes and 69 physical GHX1 blocks. Their fingerprint is

```text
8f6eb7dfcde2912bd8a575de7bcf198ad09666026717a99a07755a8e087cb41d
```

## Highly repetitive predictive columns

The initial measurements below describe [the packet search at `8dcefd4`](https://github.com/deatuamae67-crypto/GHX---Gods-Hand-Extreme-Chart/commit/8dcefd4c65b98373c06da4efd92dc4432346dcec). The [follow-up comparison](#counting-offset-changes) includes the complete-file guard.

The [automatic writer](AUTOMATIC.md#how-a-block-is-selected) tried one extra Zstandard frame for eligible ID 8 packets. The comparison used [main after PR 23](https://github.com/deatuamae67-crypto/GHX---Gods-Hand-Extreme-Chart/commit/0b52d577952a523025210094b27d96f9c76de62e), the [pack list at 620c703](https://github.com/deatuamae67-crypto/Gods-Hand-of-Principality-And-Demise/blob/620c70319ba2b3e71df559eb9beb3eb12cd12137/modpacks/packs.txt) and the PulseForge revision above. Both real source fingerprints matched. The complete native archives saved **3,932 bytes (0.605%)**. No file grew in either sample.

| Native sample | Charts | Notes | Main bytes | New bytes | Smaller | Byte-identical |
|---|---:|---:|---:|---:|---:|---:|
| Default | 139 | 575,525 | 309,460 | 309,033 | 2 | 137 |
| Large | 17 | 4,384,635 | 340,738 | 337,233 | 17 | 0 |
| All real charts | 156 | 4,960,160 | 650,198 | 646,266 | 19 | 137 |
| Synthetic | 20 | 1,033,680 | 251,077 | 250,840 | 3 | 17 |

Of 212 real blocks, 59 changed. Each retained its codec, row count, raw size, digest and exact filtered bytes. The packets saved 3,928 bytes. Changed block offsets in compressed manifests accounted for the other four bytes overall. A smaller packet can still change the manifest size in either direction. A separate run of the Python writers reduced the real files from 650,250 to 646,320 bytes and the synthetic files from 251,284 to 251,047 bytes. The same numbers of files shrank in each implementation.

### Cost and playback

Both native builds used GCC 14.2, C++17, `-O3`, zlib 1.3.1 and Zstandard 1.5.7 on a shared Linux host. Each sample ran three alternating rounds, with both builds pinned to the same CPU within a sample. Each build read its own output. Times are sums of per-chart medians except for the median of chart medians for resident positions. Each reader process measured seven fresh opens or seven batches of 100,000 seeded lookups.

| Measurement | Real main | Real new | Synthetic main | Synthetic new |
|---|---:|---:|---:|---:|
| CLI pack (s) | 24.569 | 30.612 | 3.178 | 5.144 |
| Verified open (ms) | 1,104.972 | 1,116.498 | 163.170 | 151.347 |
| Full scan (ms) | 731.693 | 754.009 | 123.360 | 116.080 |
| Warm window (µs) | 518.275 | 504.116 | 10,259.214 | 9,520.582 |
| Resident position (ns) | 52.730 | 52.619 | 55.627 | 55.476 |

Packing took 24.6% longer on real charts and 61.9% longer on synthetic inputs. The 130,000-note sparse case saved 153 bytes but packing rose from 194 to 1,243 ms. A separate replay of the eligible filtered inputs with level 21 saved only 2,101 packet bytes on real charts and 16 on synthetic charts. Level 22 saved 3,928 and 237 respectively. The 12,000-note regression test also exercises a loss. With Zstandard 1.5.7 the writer kept the original 324-byte packet over a 327-byte candidate.

Real verified opens and scans took 1.04% and 3.05% longer in the three-round comparison. The default sample's median resident lookup rose from 44.993 to 47.035 ns. In the large sample it fell from 95.781 to 93.494 ns. Both builds reported 156,978,456 cached bytes across the real charts. A second check used the same reader for both archives in one process, alternating order for 12 rounds after two warm-ups. With thread CPU time and 100,000 seeded lookups per open, real opens totaled 1,210.659 and 1,168.187 ms and median resident lookups took 52.946 and 53.007 ns. Each version had the faster lookup in six rounds. These results do not establish a playback speedup.

An individual regression persisted on the 420,783-note chart. It saved 119 bytes, but verified open rose from 73.25 to 93.22 ms. A ten-round repeat with both native builds after two warm-ups measured 88.04 and 101.45 ms. The same repeat reversed the initial lookup slowdown, measuring 147.61 and 132.49 ns per position.

The reference reader checked each native candidate against the source, including metadata, section membership and every ordered note. The independent validator and both native readers also checked the outputs. A shuffled walk matched section and exact JSON bytes against sequential decoding at all 5,993,840 native candidate positions. Every visit hit the cache without another decode. [O(1) positioning](AUTOMATIC.md#looking-up-individual-notes) requires the ordinal directory and resident blocks with summaries. Verification remains linear in the input.

### Synthetic inputs for the ID 8 comparison

Use song name `test`, BPM 120 and an empty events array. Split the rows after the first third, rounded down. Between the two populated sections insert an empty section and a section with only `mustHitSection` set to true. Give the final section the label `á,α`. Start indices at zero and reset Python's `random.Random(437)` for each input.

- Use counts one below, at and one above each of 128, 4,096, 8,192, 65,536 and 131,072. At multiples of 113 use `[-i/8,5,0,"α",{"tags":["a,b",true]}]`. Otherwise, at indices congruent to 1 modulo 7 store a duplicate of the preceding note. For other rows use time `12*(i//3)`, lane `rng.randrange(8)` and hold 125 at multiples of 41 or zero elsewhere.
- Use the `sparse_chords` fixture in [test_automatic.py](../tests/test_automatic.py) with 20,000, 65,536 and 130,000 notes.
- Use 131,072 identical records `[-1,3,2,"á"]` and a separate 60,000-note chart with `[120*(i//4),i%4,0]`. Each occurrence is an individual array.

### Counting offset changes

The initial [packet search](https://github.com/deatuamae67-crypto/GHX---Gods-Hand-Extreme-Chart/commit/8dcefd4c65b98373c06da4efd92dc4432346dcec) could save one byte in the first block and add two bytes to the compressed manifest. For example, changing the second block's offset from 538 to 537 made a 766-byte file grow to 767 bytes. The [first correction at `da0e9a5`](https://github.com/deatuamae67-crypto/GHX---Gods-Hand-Extreme-Chart/commit/da0e9a5cb22996be540ad4fb84740c1853a580cd) compared the complete alternatives and kept the original on ties.

A fresh comparison with `0b52d57` matched both real corpus fingerprints. All 156 real and 20 original synthetic files were byte-identical to the initial PR output. The reference writers also reproduced the original aggregate savings of 3,930 and 237 bytes. Four additional synthetic charts exercised two losses, one tie and one win. The following sizes include headers, every physical record, the stored manifest and the footer.

| Two-block input | Native main | Native PR before | Native corrected | Python main | Python PR before | Python corrected |
|---|---:|---:|---:|---:|---:|---:|
| Offset change | 766 | 767 | 766 | 765 | 766 | 765 |
| Longer metadata | 840 | 841 | 840 | 839 | 840 | 839 |
| Equal final sizes | 761 | 761 | 761 | 759 | 759 | 759 |
| Smaller file | 579 | 569 | 569 | 578 | 568 | 568 |

To reproduce the first and fourth rows, use `offset_chart(522)` and `offset_chart(230)` from [the automatic tests](../tests/test_automatic.py). For the second and third rows start from the first fixture. Insert 100 or two empty sections respectively after the first section, with keys `mustHitSection` (false on even zero-based indices), `sectionNotes` and `sectionBeats` (4). In the second fixture use song name `5231d9c02rhglagy7u`, BPM 233 and final timestamps 62154, 62154 and 253893. In the third use BPM 120 and timestamps −3, −3 and 9. Each chart has 110,416 explicit rows. Exact byte counts depend on the compression libraries.

For this rerun the native pack command ran three times per input per build on one CPU, rotating the order of the three builds. For playback a single native reader build opened both files in alternating order over 12 timed pairs after two warm-ups. Each verified open preceded 100,000 resident ordinal lookups using the same positions from `mt19937_64(437)`. The table sums per-chart median wall time for packing and thread CPU time for opening. Lookup cost is the median across chart medians. These timings are a separate run from the initial measurements above.

| Sample | Pack main → initial PR → corrected (s) | Verified open main → corrected (ms) | Resident position main → corrected (ns) |
|---|---:|---:|---:|
| 156 real charts | 32.015 → 39.974 → 39.867 | 1,250.437 → 1,225.326 | 55.373 → 54.712 |
| 20 original synthetic charts | 3.566 → 5.192 → 5.230 | 167.543 → 170.122 | 69.137 → 87.545 |
| 4 offset fixtures | 0.557 → 0.625 → 0.624 | 52.086 → 52.728 | 165.086 → 174.720 |

Real packing took 24.5% longer than main. The 0.27% difference between the two PR versions was small relative to run-to-run variation. For the 379,502-note chart, verified opening went from 86.44 to 91.23 ms. A separate 36-pair repeat measured 79.53 to 78.42 ms. The same repeat on the 420,783-note chart measured 91.31 to 88.20 ms for opening but 269.59 to 306.68 ns per resident lookup.

The initial 12 pairs showed a 26.6% increase in median lookup cost across the 20 original synthetic charts. In 36 more pairs on those inputs it went from 65.18 to 66.29 ns (+1.7%). Each file set had the lower median in 18 rounds. Opening those charts totaled 164.95 and 164.84 ms in the repeat. These results do not establish a consistent change in playback speed.

For all 180 inputs the reference comparison checked sections, metadata and ordered notes against the source. Both native readers agreed on the exact ordered record bytes. A shuffled walk compared all 6,435,504 candidate positions with sequential decoding across 245 blocks. Every lookup returned the expected section and JSON bytes exactly once, with no new block decode. Playback uses the same O(1) resident lookup and retains the same cache allocation. Opening and verification still scan the records.

At `da0e9a5` the comparison could retain two compressed suffixes during packing. In a separate test, four records with large random text fields after the first block pushed both suffixes past the 1 MiB memory threshold. Both writers read back the spilled data correctly. The native output was 1,330,793 bytes, ten bytes smaller than on main. A simulated Python copy failure left the existing destination intact.

### Keeping the final frame

The [flat writer at `1a7fb9f`](https://github.com/deatuamae67-crypto/GHX---Gods-Hand-Extreme-Chart/commit/1a7fb9f62a47069dcfb8fad0eae42525dee024cc) could keep the smaller final packet even when the previous packet made the compressed offset table larger. In `final_frame_chart()` the original native packets took 478 and 289 bytes. Refining both gave 477 and 279 bytes but added two manifest bytes. Keeping 478 and 279 restored the cheaper offset table. The complete file went from 1,062 bytes on main to 1,053 at `da0e9a5` and 1,052 at `1a7fb9f`. Python measured 1,061, 1,052 and 1,051 bytes respectively.

We checked all four combinations of the two encoded packets with their matching manifests and fixed-width footers. In order of no refinement, last only, first only and both, the native archives took 1,062, 1,052, 1,063 and 1,053 bytes. With lane period 524 in the second block they took 1,253, 1,251, 1,254 and 1,252 bytes. Both writers matched their respective smallest archives byte for byte in both cases.

We discarded a version that always chose the smaller final packet. In `final_frame_chart(repeated=True)` it saved one byte at the cost of losing native decode reuse. In 48 alternating pairs, opening rose from 26.53 to 31.26 ms and resident positioning from 121.02 to 203.13 ns. Repeating with reversed file order confirmed the slowdown. Matching original packets now stay paired. Each occurrence still has a separate complete physical frame.

For this run the [pack list at 6d6a65c](https://github.com/deatuamae67-crypto/Gods-Hand-of-Principality-And-Demise/blob/6d6a65c9b13384e31c57a59c3a014a721835a993/modpacks/packs.txt) matched the previous list. One 8,702,284-byte source could not be retrieved. We excluded its 379,502 notes from every build in this comparison. The 139 default charts matched the fingerprint above. The 16 available large charts had fingerprint `2430349f0d219f1abb36a2444eb48da78d09c629745dae69269abb13c25ebc8e`. We checked each source against its Git blob ID and SHA-256.

We repeated the three rotating native pack rounds and 12 paired opens described above with main at `0b52d57`. Each timed open included full verification and preceded 100,000 seeded resident lookups. The table compares main with this update. Sizes include the complete GHX1 container.

| Sample | Notes | File bytes | CLI pack (s) | Verified open (ms) | Resident position (ns) |
|---|---:|---:|---:|---:|---:|
| 155 real | 4,580,658 | 626,148 → 622,470 | 32.863 → 43.425 | 1,207.424 → 1,208.673 | 56.395 → 56.279 |
| 34 synthetic | 3,381,783 | 5,252,662 → 5,252,371 | 20.900 → 25.180 | 579.691 → 579.609 | 107.516 → 106.199 |
| Of which 10 final-frame cases | 1,906,439 | 4,998,639 → 4,998,595 | 15.172 → 17.150 | 319.209 → 319.197 | 121.691 → 121.457 |

Against main, 18 real and 11 synthetic native files shrank. The other 160 were byte-identical. Python went from 626,197 to 622,520 real bytes and 5,252,851 to 5,252,560 synthetic bytes. Against `da0e9a5`, both writers saved two additional bytes across the two distinct pairs. The other 187 archives were byte-identical. Both implementations preserved source metadata, section membership and all ordered notes. Independent validation and native record comparisons passed. A shuffled walk matched every section and exact JSON bytes at all 7,962,441 positions across 265 native blocks with no additional decode.

Real packing took 32.1% longer than main. The `da0e9a5` time was 40.429 s. On just the 18 affected real inputs it went from 30.615 to 33.441 s with this update. A repeat with four alternating pairs on those inputs measured 31.566 → 29.224 s, with 37 of 72 faster packs. The difference between PR versions changed sign on this shared host. Verified opening on the real sample was 0.10% slower than main. The median resident lookup was 0.21% faster. Neither establishes a playback speedup.

Against `da0e9a5` the ten final-frame cases took 340.67 → 346.15 ms to open and 175.24 → 182.91 ns per resident lookup over 24 pairs. On just the two changed files, 48 pairs measured 65.44 → 64.30 ms and 223.26 → 226.90 ns. Reversing file order for 48 more pairs gave 71.07 → 67.76 ms and 238.41 → 257.58 ns. The larger increase in median lookup cost across these two repeats was 8.0%. The reader and cache allocations were unchanged.

We instrumented the native writer to count the bytes appended to both temporary suffixes. On real charts this fell from 484,649 to 390,624 bytes (−19.4%). On synthetic inputs it fell from 10,011,631 to 8,007,707 bytes. These counts measure data copied into the suffixes, including in-memory writes. They do not measure peak memory or physical disk traffic. The four-worker instrumented archives exactly matched the serial outputs.

On the four-text-row case below, the native CLI at `da0e9a5` failed to create a temporary file with a Linux limit of five open file descriptors. Both suffixes had crossed 1 MiB. At `1a7fb9f` the command wrote the same 1,330,793 bytes at limits of five, six and 64. Python also went from two temporary files on disk to zero. With seven text rows, the earlier frames alone exceeded the threshold. Both versions required more than five descriptors and produced 2,328,837 bytes at 64. The change trades the final writes for keeping one pending frame and its optional alternative in memory. An injected copy error in Python left the original destination intact.

The ten additional inputs use these variations of the [automatic fixtures](../tests/test_automatic.py) alongside the previous 24 synthetic cases.

- Use `final_frame_chart()` with the second window's lane period set to 230, 524 and 522. For another period-522 pair use song name `123`, BPM 120 and 62 empty sections.
- Double the first section's rows in `offset_chart(522)`. Keep the final three records for one input and empty the final section for another.
- Prepend 139,810 copies of `[2,0,0]` as individual rows to the first section of `offset_chart(230)`. Use BPM 120, the two extra empty sections from the earlier tie fixture and final timestamps −3, −3 and 9.
- In `offset_chart(230)` replace the final section's rows with four arrays `[0,1,1,rng.randbytes(320000).hex()]`, starting with a fresh `random.Random(437)`. Also test the same tail with lane period 522, title `538,9983961` and BPM 269. For the last case append the first three text rows to the four in the period-230 case.

### One temporary stream for both layouts

The [automatic flat writers](AUTOMATIC.md#counting-the-compressed-offsets) previously buffered two copies of every unchanged frame between the first successful level-22 trial and the last block. The shared stream now stages each such frame once. For a changed block the two packets share a 52-byte header. Each entry costs four bytes for the alternative length, so even a pair of different packets saves 48 temporary bytes. The two candidate offset tables still count full physical frames independently.

On Linux we repeated the seven-text-row test with soft and hard `RLIMIT_NOFILE` limits of 5, 6, 7 and 64. We also appended the first three or the first six rows of that tail to reach 10 or 13 rows. A separate 10-row case uses period 522, title `538,9983961` and BPM 269 so that the original offset table wins after spilling. The [native regression test](../tests/native_writer_conformance.py) uses 10 independently drawn text fields at a limit of six.

| Text rows | Lowest working limit tested at `1a7fb9f` | Lowest now | Native archive bytes |
|---|---:|---:|---:|
| 7 | 6 | 5 | 2,328,837 |
| 10 | 7 | 5 | 3,326,887 |
| 13 | 7 | 6 | 4,327,190 |

Two 1 MiB thresholds became one 2 MiB threshold. With 7 rows no temporary file was needed. With 10 the native writer could defer the spill until the input closed. With 13 it needed one extra descriptor during input and still failed at five. Python kept the existing destination and closed the temporary file when we injected a short read or an I/O error during replay. The threshold covers staged bytes only. Buffer capacity, pending frames and the manifest add to peak memory. Replay walks the whole stream and can read both payloads from disk even when only one is selected.

The [pack list at `da49eb5`](https://github.com/deatuamae67-crypto/Gods-Hand-of-Principality-And-Demise/blob/da49eb5114095e01f3e434760aec9f7274a0d38a/modpacks/packs.txt) still named the same 14 folders and PulseForge revision. The 8,702,284-byte source was still unavailable. The 155 retrieved charts matched the two fingerprints in the [previous run](#keeping-the-final-frame). We added the three longer cases above to the same 34 synthetic inputs.

The four-worker native run measured **390,624 → 365,411 bytes** staged across the real charts (−6.45%) and **27,982,324 → 14,001,686 bytes** across the synthetic inputs, relative to `1a7fb9f`. The real sample used memory only. The number of temporary files across the synthetic sample fell from eight to three. Smaller writes increased the number of append calls from 84 to 122 and 66 to 85 respectively. These byte totals include the in-memory data and the temporary length fields. Physical disk traffic and peak memory can differ.

Both the serial and four-worker native outputs matched `1a7fb9f` byte for byte on all 192 inputs. The Python writer also reproduced its own previous outputs. The table measures the whole PR against main at `0b52d57` with the same three rotating pack rounds, 12 paired verified opens and 100,000 seeded lookups per open as above.

| Native sample | Notes | Complete bytes | CLI pack (s) | Verified open (ms) | Resident position (ns) |
|---|---:|---:|---:|---:|---:|
| 155 real | 4,580,658 | 626,148 → 622,470 | 31.597 → 39.161 | 1,160.563 → 1,175.962 | 55.186 → 55.139 |
| 37 synthetic | 3,713,055 | 16,233,846 → 16,233,535 | 39.225 → 40.805 | 625.983 → 622.265 | 71.225 → 76.837 |

The PR shrank 18 real and 13 synthetic native files. The rest were byte-identical to main. Python measured 626,197 → 622,520 real bytes and 16,234,031 → 16,233,720 synthetic bytes. The source checks covered metadata, sections, duplicates and every ordered note. Independent validation and native record comparisons passed. All 8,293,713 shuffled native lookups across 281 blocks matched the sequential section and JSON bytes with zero extra decodes.

Native packing took 23.9% longer than main on real inputs and 4.0% longer on synthetic inputs. Against `1a7fb9f` the increases were 0.5% and 4.1%. Four more alternating pairs on the 18 changed real inputs went from 24.732 to 24.782 s, with the shared stream faster in 31 of 72 packs.

Real verified opens cost 1.33% more than main in the first run. On the 18 changed files, 36 more pairs in reverse chart order measured 1,056.16 → 1,047.24 ms for opening and 172.65 → 170.59 ns for resident positions. The largest initial opening regression, 50.01 → 57.43 ms on a 254,319-note chart, did not recur (66.25 → 66.07 ms). The synthetic median lookup cost rose 7.88% initially. Repeating all 37 synthetic cases for 36 pairs gave 92.18 → 89.94 ns, with each version faster in 18 rounds. Some individual costs rose, including a 135.33 → 162.83 ns lookup on the 130,000-note sparse case in that repeat. Cache allocations matched throughout. The results do not establish a playback speedup.

### Long matches and tap decoding

We repeated the comparison with the [same pack list](https://github.com/deatuamae67-crypto/Gods-Hand-of-Principality-And-Demise/blob/da49eb5114095e01f3e434760aec9f7274a0d38a/modpacks/packs.txt) and pinned PulseForge revision. The same 155 charts matched both [source fingerprints](#keeping-the-final-frame) and their Git blob IDs. The 8,702,284-byte source remained unavailable and is excluded from all builds.

Of 206 real blocks, 54 qualified for the level-22 trial. For 22 of those the packet started at 512 bytes or more and level 22 saved less than 1/64 of its size. Trying [longer matches](AUTOMATIC.md#how-a-block-is-selected) once after this small win improved eight packets in six files over [the previous PR version](https://github.com/deatuamae67-crypto/GHX---Gods-Hand-Extreme-Chart/commit/b68850413c356fa6c21273b4e672e60653a9abbb). The filtered bytes matched exactly. The packets saved 245 bytes and the compressed manifests cost three extra bytes in total. The complete native files saved **242 more bytes**, bringing the reduction from main to **3,920 bytes (0.626%)**. No measured file grew. The layout comparison protects the original pre-trial layout. It does not search every possible combination of frames.

Replacing level 22 outright with the new search would have made 36 of the 54 packets larger. Raising just the target length to 3,200 improved the aggregate but lost on three packets and took 23.94 seconds of CPU time against 7.33 for level 22. We discarded both replacements. The 22 extra trials took 0.42 seconds in the same isolated Python replay. These settings were selected on this sample and may perform differently on other inputs.

For synthetic coverage, add three cases to the 37 above. Use song name `test`, BPM 120 and one section for [irregular_taps](../tests/test_automatic.py) with arguments `(30000, 301)` and `(6000, 24)`. With Zstandard 1.5.7 the first packet went from 588 to 580 to 551 bytes. The second went from 623 to 617 bytes and rejected a 636-byte trial. For the third case start with 6,000 rows `[5*i,i%10,0]`. At each multiple `j` of 128 replace eight consecutive rows with the following arrays. Split after 2,137 rows and insert an empty section object between the two populated sections.

```python
[[j,0,0], [j,9,0,None], [j,61,1], [j,7,0], [j,7,0], [-10,250,0], [j,3,2.50], [j,6,0,"α"]]
```

We used three rotating native CLI pack rounds per input on one CPU. For each reader comparison we alternated the two decoders in one process pinned to another core, using each build's archives. Each of 12 measured pairs after two warm-ups used a fresh fully verified open and 100,000 resident positions from `mt19937_64(437)` modulo the chart length. We report sums of per-chart medians for elapsed packing and thread CPU opening time, and the median of chart medians for thread CPU time per lookup. The two reader comparisons ran separately on a shared Linux host with the input order reversed for the second comparison.

| Native sample and baseline | Complete bytes | CLI pack (s) | Verified open (ms) | Resident position (ns) |
|---|---:|---:|---:|---:|
| 155 real vs main `0b52d57` | 626,148 → 622,228 | 38.618 → 47.689 | 1,206.160 → 1,065.741 | 56.839 → 56.405 |
| 155 real vs `b688504` | 622,470 → 622,228 | 47.574 → 47.689 | 1,280.572 → 1,157.578 | 60.261 → 60.004 |
| 40 synthetic vs main | 16,236,101 → 16,235,747 | 65.303 → 65.535 | 886.585 → 874.244 | 109.383 → 117.083 |
| 40 synthetic vs `b688504` | 16,235,776 → 16,235,747 | 67.350 → 65.535 | 869.815 → 858.570 | 124.770 → 118.051 |

The native writer shrank 18 real and 15 synthetic files relative to main. The others were byte-identical. The Python writer measured 626,197 → 622,520 → 622,279 real bytes and 16,236,286 → 16,235,961 → 16,235,932 synthetic bytes in the order main, `b688504`, this change. Only the 30,000-row case shrank further among the synthetic files (741 → 712 bytes in both implementations).

Real packing cost 23.49% more elapsed time than main and 0.24% more than `b688504`. In four additional alternating pairs on the 18 changed real inputs, elapsed time rose from 41.27 to 43.85 s and process CPU time from 37.50 to 37.59 s. The synthetic aggregate masks a cost on the [first 20 synthetic charts](#synthetic-inputs-for-the-id-8-comparison). Their elapsed pack time rose from 5.27 to 8.59 s against main. Large text cases dominated the full synthetic sample.

Real verified opening took **11.64% less time than main** and **9.60% less than `b688504`**, winning 11 of 12 rounds in each comparison. Total resident bytes were unchanged at 144,847,312 for 4,580,658 real notes and 110,940,033 for 3,755,055 synthetic notes. Synthetic lookup took 7.04% longer than main. Repeating all 40 cases in reverse order for 36 pairs measured 122.35 → 124.74 ns (+1.95%). On the 65,536-row mixed fixture, opening rose from 15.39 to 18.61 ms initially and from 15.42 to 15.76 ms in the repeat. Its ID 24 archive was byte-identical. On one real 110,025-note file the initial 130.59 → 126.24 ns lookup reversed to 154.87 → 196.14 ns on retest.

To isolate decoder cost, we replayed the same 54 ID 8 packets from `b688504` (3,238,518 rows) with both versions of `decode_block`. Each result matched the reference bytes. Median total CPU time went from 420.57 to 322.54 ms. The new decoder won all 24 paired rounds after two warm-ups. This measurement excludes opening, indexing and lookups.

We also compared `b688504` with this change on the 18 real files that differ from main. In 36 additional pairs, verified opening fell from 1,550.50 to 1,391.38 ms and resident lookup rose from 347.14 to 353.91 ns. A check with separate, unmodified reader builds used four alternating process pairs per chart and eight timed opens per process. Opening fell from 1,084.44 to 990.94 ms and lookup rose from 259.53 to 263.38 ns. One 110,025-note chart took 31.17 ms to open against 29.96 ms in this repeat. The lookup code is unchanged and we measured no consistent speedup there.

Both the one-worker and four-worker native writers produced identical files for every input. We verified the metadata, section numbers and ordered records against each source, checked both directions with the old and new native readers, and ran the independent validator. A shuffled walk of all 8,335,713 candidate positions across 284 blocks matched the section and exact JSON bytes of sequential decoding without a single cache miss or extra decode. The same walk passed with the previous reader. [O(1) positioning](AUTOMATIC.md#looking-up-individual-notes) requires the ordinal directory and blocks with their summaries in memory. Full verification still reads every record.

### Exact decimal time bounds

In the [previous writer at `80b8222`](https://github.com/deatuamae67-crypto/GHX---Gods-Hand-Extreme-Chart/commit/80b822290e3d59b27eff3f794979f3b1e8ca8bb1), the spelling of an index entry could decide which block layout won. The [bounded trial](AUTOMATIC.md#counting-the-compressed-offsets) compares both spellings on each eligible layout. On the 155 real files the native writer saved **264 more bytes** entirely in the stored manifests (55,003 → 54,739). All block bytes and offsets matched `80b8222`. Of the 155 files, 118 shrank and 37 stayed byte-identical. Always using fixed point when it fits would have grown 26 files by 44 bytes in total. Keeping only strictly shorter tokens saved 226 bytes after selection. Allowing equal-width tokens accounted for the other 38 bytes.

We used the 14 plain folder entries in the [updated pack list](https://github.com/deatuamae67-crypto/Gods-Hand-of-Principality-And-Demise/blob/1c239465bc497c93165ed620b3c09d9b24672093/modpacks/packs.txt) and the same pinned PulseForge revision. The 139 small and 16 large sources matched both [fingerprints](#keeping-the-final-frame) and their Git blob IDs. We excluded the unavailable 8,702,284-byte source from every build. No chart is distributed.

We regenerated the [40 synthetic cases](#long-matches-and-tap-decoding) and packed the same sources on all three builds. For the last three use compact Python JSON with ASCII escaping, song name `test`, BPM 120 and one section for each of the two irregular tap fixtures. Use `{}` between the two populated sections of the mixed case. The combined synthetic fingerprint using the [selection method](#selection) was `c45d992477ffdc354c32065750e6992f89f208514cb71603b150dbc23ace8849`. With Zstandard 1.5.7 the two irregular tap fixtures gave 646- and 651-byte packets at `80b8222`, different from the earlier measurements. All comparisons below use fresh baselines.

We used the [same timing method](#long-matches-and-tap-decoding) with three rotating CLI rounds, 12 paired fully verified opens after two warm-ups and 100,000 seeded lookups per open. Each reader used its own build's archives. The comparison with main alternated the decoders in one process. The comparison with `80b8222` used the same decoder for both archives in reverse input order. Times in separate comparisons on this shared Linux host can vary.

| Native sample and baseline | Complete bytes | CLI pack (s) | Verified open (ms) | Resident position (ns) |
|---|---:|---:|---:|---:|
| 155 real vs main `0b52d57` | 626,148 → 621,964 | 44.363 → 54.709 | 1,453.709 → 1,279.360 | 62.281 → 62.301 |
| 155 real vs `80b8222` | 622,228 → 621,964 | 52.992 → 54.709 | 1,182.252 → 1,211.086 | 60.855 → 61.117 |
| 40 synthetic vs main | 16,236,219 → 16,235,781 | 68.187 → 72.233 | 932.822 → 903.824 | 143.909 → 138.640 |
| 40 synthetic vs `80b8222` | 16,235,876 → 16,235,781 | 73.187 → 72.233 | 994.507 → 970.596 | 133.721 → 127.327 |

Against main the native writer saved **4,184 real bytes (0.668%)**. It shrank 123 real and 39 synthetic files. The others were byte-identical. All 39 synthetic files also shrank against `80b8222`. Python produced 626,197 → 622,279 → 622,001 real bytes and 16,236,404 → 16,236,061 → 16,236,020 synthetic bytes in the order main, `80b8222`, this change. Its new trial shrank 63 real and 12 synthetic archives. No file grew in either implementation.

Real packing took 23.32% longer than main and 3.24% longer than `80b8222`. Two further alternating pairs in reverse chart order measured 56.493 → 56.761 s (+0.47%) against `80b8222`. To isolate the extra compression, we replayed the 155 real manifests with the previous winning offsets and both spellings prepared in advance. The median thread CPU cost of the native envelope search rose from 76.49 to 161.86 ms over 32 alternating pairs after three warm-ups. The 64 KiB table and 1 MiB manifest limits bound this work. On the first 20 synthetic files the CLI cost rose from 5.121 s on main and 8.632 s at `80b8222` to 9.483 s. Faster packing of the three large text cases relative to `80b8222` masks that cost in the full synthetic sample.

The full PR reduced real verified opening time by **11.99%** against main. A repeat with the input order reversed for 24 pairs measured 1,397.701 → 1,254.078 ms (−10.28%) and 61.605 → 62.146 ns per resident lookup (+0.88%). Synthetic lookup changed direction in the repeat, rising from 138.489 to 142.651 ns (+3.00%). We found no consistent lookup speedup.

Against `80b8222` the real opening cost rose 2.44% and resident lookup rose 0.43%. Repeating 24 pairs in reverse order measured 1,226.933 → 1,231.813 ms (+0.40%) and 60.727 → 60.846 ns (+0.20%). Even a byte-identical 420,783-row archive took 124.57 → 137.19 ms in that repeat. Synthetic opening and lookup fell 0.31% and 1.69% overall in the repeat, but opening the 130,000-row sparse chart rose from 22.73 to 32.79 ms. The index trial changes no reader code. Resident storage stayed at 144,847,312 real bytes and 110,940,033 synthetic bytes.

We also timed separate, unmodified reader builds on the 155 real charts against `80b8222`. Two alternating process pairs per chart with four timed opens each gave 1,243.575 → 1,327.956 ms (+6.79%) and 57.762 → 59.274 ns (+2.62%). Four process pairs in reverse chart order gave 1,187.431 → 1,198.488 ms (+0.93%) and 56.894 → 56.533 ns (−0.64%). On one 110,025-row file the initial 37.34 → 73.99 ms opening regression reversed to 30.50 → 29.71 ms.

Two native synthetic archives switched layouts. With the doubled first section of `offset_chart(522)` and the last section empty, two identical 478-byte packets became two 477-byte packets (1,229 → 1,226 bytes overall). Keeping the last three records switched the pair back to 478 bytes each but saved three bytes in the manifest (1,304 → 1,303). Both occurrences still have independent frames. In 36 extra paired runs against `80b8222`, the empty-tail case opened in 25.86 → 26.07 ms and the three-row tail in 32.79 → 31.79 ms. Their resident lookups took 166.61 → 161.79 ns and 207.32 → 200.48 ns respectively.

In the separate [bound_offset_chart test](../tests/test_automatic.py), changing the index spelling after choosing a layout would miss a byte. Moving the second offset from 538 to 537 reduced the complete native file from 764 to 762 bytes and the Python file from 770 to 762 bytes with the new search.

In two extra checks outside the timing sample, `irregular_taps(8000, 24)` gave a 793-byte level-22 packet and a 791-byte longer-match packet. With `(6000, 18)` we kept the 844-byte packet over a 871-byte alternative. These cases exercise a win and a loss where the regenerated 30,000- and 6,000-row fixtures skipped the longer search or tied. The index trial saved one additional native byte on each.

We checked source metadata, section membership and every ordered record, including duplicates. Independent validation and old and new native readers agreed. One and four workers produced identical bytes on all 195 inputs. Both the previous and current native readers matched the sequential section and JSON bytes at all 8,335,713 shuffled positions across 284 blocks, with no cache misses or extra decodes. The [O(1) position lookup](AUTOMATIC.md#looking-up-individual-notes) still needs the ordinal index, decoded blocks and summaries in memory. Full verification scans every record.

The instrumented native writer passed AddressSanitizer and UndefinedBehaviorSanitizer checks with leak detection disabled. We compared 16,001 time values including exponents of ±1,000,000,000, checking exact equality and token length. For one record per block at time 10, the trial reduced a 3,276-block file from 232,602 to 232,540 bytes. The next block pushed the original triples over 64 KiB and the native output stayed byte-identical at 232,673 bytes.

## Byte-aligned fractional timestamps

We compared the [automatic GHX1 writer](AUTOMATIC.md#how-a-block-is-selected) against [main at `85e876c`](https://github.com/deatuamae67-crypto/GHX---Gods-Hand-Extreme-Chart/commit/85e876c5037452523576d500f9b0eb0cc3ade919). We rechecked the [pack list, source revisions and fingerprints](#exact-decimal-time-bounds) and used the same 139 small charts, 16 large charts and 40 synthetic inputs for both builds. The 8,702,284-byte source was unavailable to both. The benchmark includes no mod charts.

The 155 complete native archives shrank by **73,167 bytes (11.764%)**. Across 4,580,658 records that is **1.0862 → 0.9585 bits per record**, counting every header, checksum, index and footer. This ratio divides total bits by total notes. The largest repetitive charts carry more weight. Only 15 charts shrank, by 388 to 11,752 bytes each. The other 140 and all 40 original synthetic files stayed byte-identical.

In 23 of 206 real blocks only the timestamp representation changed. The other four stored streams matched byte for byte. The complete ID 24 packets saved 73,162 bytes. The compressed manifests saved five more (54,739 → 54,734). The new timestamp streams contain one physical residual per row, including zeros. In these blocks, 1,250,314 rows took 5,965,522 → 7,678,724 bytes **before** entropy coding. The extra bytes let repeated sequences line up. The encoder can hold up to 1 MiB of aligned data per worker in addition to the original directory, compressor workspace and the [offset comparison](AUTOMATIC.md#counting-the-compressed-offsets). This comparison groups earlier refinements and does not search every mixed layout.

We discarded a version using raw LZMA2 on every eligible column. It reached 548,433 real bytes but slowed verified opening on the 9,593- and 12,456-row charts by 3.04% and 5.20% in 96 paired trials against main. Using Zstandard level 19 below 64 KiB cost 364 bytes across the two files and measured +1.10% and −0.19% respectively. The other 153 outputs matched the first version. We chose the threshold on this sample.

Both native builds used GCC 14.2, C++17, `-O3`, zlib 1.3.1 and Zstandard 1.5.7 on shared Linux. Packing times are sums of per-chart median process CPU seconds over four alternating single-worker CLI pairs. Each pair used the same CPU. The three large synthetic text cases ran on separate cores. The playback harness linked both decoders to the same reader and alternated their order using each build's own archives. After two warm-up pairs we timed 12 pairs of fresh, fully verified opens with the OS cache available, then 100,000 `visit_note` calls per open at identical positions (`mt19937_64`, seed 437, modulo note count). Open times sum per-chart median thread CPU times. Position times take the median across per-chart medians.

| Native sample | Complete bytes | Pack CPU (s) | Verified open (ms) | Resident position (ns) |
|---|---:|---:|---:|---:|
| 155 real | 621,964 → 548,797 | 40.270 → 44.650 | 1,226.821 → 1,213.084 | 61.210 → 60.861 |
| 15 changed, included above | 263,549 → 190,382 | 15.809 → 19.111 | 478.010 → 478.109 | 115.320 → 97.798 |
| 40 synthetic | 16,235,781 → 16,235,781 | 53.602 → 54.404 | 916.415 → 924.796 | 121.364 → 122.929 |

Real packing used **10.88% more CPU** overall and 20.89% more on the 15 changed files. Elapsed CLI time rose from 43.386 to 48.508 s on the real sample. The Python writer produced 622,001 → 548,831 real bytes and 16,236,020 bytes in both synthetic runs. The same 15 files shrank. Neither writer grew any file in the sample.

We found no consistent speedup in verified opening. On the real sample it fell 1.12% in the table and rose 0.92% in a repeat with 24 pairs in reverse input order (960.927 → 969.795 ms). One unchanged 400,054-row file accounted for 10.692 ms of that increase. Real resident access measured 50.350 → 50.148 ns in the repeat. Synthetic opening and lookup were slower in both runs, by 0.21% and 3.34% in the repeat. Host load varied between runs. The position lookup code did not change.

On the 15 changed charts, 36 additional pairs gave 412.152 → 407.144 ms for verification and 79.380 → 71.570 ns per position. Six alternating process pairs using the standalone readers with four timed opens each gave 471.863 → 460.078 ms and 74.680 → 73.218 ns. One 172,973-row chart regressed from 33.164 to 40.963 ms in the initial run. The same comparison gave 36.172 → 36.636 ms in the 36-pair run and 43.829 → 43.208 ms in separate processes. Cache storage was identical at 144,847,312 real and 110,940,033 synthetic bytes.

Three additional [fractional chord fixtures](../tests/test_automatic.py) cover exact high-precision timestamps, backwards steps and a duplicate across empty sections. In 36 paired runs, `(9203, 32)` used Zstandard and shrank from 2,196 to 2,105 bytes (2.737 → 2.606 ms, 69.264 → 73.378 ns). `(18145, 40)` used LZMA2 and shrank from 3,243 to 2,871 bytes (4.769 → 4.671 ms, 67.243 → 66.172 ns). `(9203, 12)` rejected the larger packet and kept all 4,447 bytes (3.316 → 3.597 ms, 102.617 → 91.174 ns).

We checked source metadata, section membership and every ordered note with both writers and independently validated the native files. Both native readers agreed on the old and new record streams. One and four workers produced identical bytes on each build. Both readers matched the sequential section and JSON at every one of the 8,335,713 shuffled ordinals across 284 candidate blocks without a miss or another decode. [O(1) lookup](AUTOMATIC.md#looking-up-individual-notes) requires the ordinal index, decoded blocks and summaries in memory. Full verification remains linear.

### Mixed ID 8 and ID 24 offsets

At [`e089ab7`](https://github.com/deatuamae67-crypto/GHX---Gods-Hand-Extreme-Chart/commit/e089ab78b79c8f1516f9965b758fba40cd002e2d), accepting both packet improvements or rolling back both could miss the smaller file that `85e876c` wrote with ID 8 alone. The [flat writer](AUTOMATIC.md#counting-the-compressed-offsets) now compares that third layout when both kinds of savings change later offsets. It can require one more offset table and one more manifest search. It reuses the same staged packets and adds no reader work or archive fields.

The [mixed fixtures](../tests/test_automatic.py) use automatic packing with a 257,632-byte block target. The first four have the same 21,808 records and differ only in the song title. In the first, the aligned timestamp packet saves two bytes (1,949 → 1,947). Moving the next two offsets from 2,009 and 3,266 to 2,007 and 3,264 adds three bytes to the stored manifest (162 → 165). Restoring both original packets would also give up 35 bytes saved on ID 8. The corrected file keeps that saving. Both implementations produced these complete file sizes on the local libraries.

| Synthetic case | Main | First PR version | Corrected |
|---|---:|---:|---:|
| Title `[8,2009,3266] 0` | 3,515 | 3,516 | 3,515 |
| Title `[8,2009,3266] 12` | 3,515 | 3,517 | 3,515 |
| Title `[8,2009,3266]` | 3,514 | 3,514 | 3,514 |
| Title `test` | 3,513 | 3,511 | 3,511 |
| Identical final ID 8 frames | 4,679 | 4,680 | 4,679 |
| ID 8 first, identical final ID 24 frames | 5,424 | 5,421 | 5,421 |
| **Total** | **24,160** | **24,159** | **24,155** |

All three builds used the native setup and seeded access pattern above. For the six cases, 36 paired rounds against main measured 34.856 → 34.408 ms for verified opening and 90.19 → 88.84 ns for resident access. A 48-pair repeat in reverse file order measured 29.037 → 28.244 ms and 79.10 → 81.08 ns (+2.50%). Against the first PR version, the same repeat measured 26.839 → 26.922 ms and 73.62 → 73.57 ns. CLI pack CPU for 12 runs rotating the three builds totalled 4.611 / 5.070 / 5.619 s in table order (sum of per-file medians). A six-run repeat gave 2.927 / 3.610 / 3.396 s. The correction took 10.83% more CPU than the first PR version in one run and 5.92% less in the other.

A separate ten-block stress case forced the temporary stream past 2 MiB. Between the two refinements we inserted seven individual `[0,1,1,text]` records with the same `random.Random(437).randbytes(320000).hex()` field and used the compact JSON of the main offset list followed by a space and `0` as the title. The correction recovered 18 bytes (2,314,917 → 2,314,899), matching main. The initial 24 pairs against the first PR version showed a large cached lookup slowdown (91.11 → 159.67 ns). Two 48-pair repeats showed +1.83% and +11.54%. In 100 pairs with one million visits per open, the same seeded sequence repeated ten times, the medians were 84.30 → 82.44 ns and verified open took 52.62 → 53.06 ms. The slowdown varied with the run and did not persist at the longer batch length.

On the same 155 real inputs, one and four workers reproduced every byte from the first PR version. The 73,167-byte saving against main was unchanged. Two alternating single-worker pairs measured 59.088 → 63.449 s of CLI CPU (+7.38%). Comparing main with the correction over 12 pairs gave 1,425.991 → 1,280.272 ms for verified opens and 61.88 → 61.68 ns per resident lookup. In reverse order the same comparison gave 1,284.526 → 1,291.994 ms (+0.58%) and 63.32 → 64.14 ns (+1.28%). On the 15 changed charts alone, resident access rose 7.62% in the first run and 0.99% in the repeat. Cache storage remained 144,847,312 bytes. Host load varied substantially. These timings do not establish a speedup.

We verified metadata, section membership and every ordered record against the sources, checked the independent decoder and compared native record streams. Both native readers visited all 4,580,658 real positions and all 152,647 positions from the six mixed cases in shuffled order. Every lookup returned the expected section and JSON, hit the cache and required no extra decode. The regression tests recompute the layout sizes with the locally installed compressors. Different versions can select different packets.

### Short aligned timestamps with isolated gaps

We compared [main at `85e876c`](https://github.com/deatuamae67-crypto/GHX---Gods-Hand-Extreme-Chart/commit/85e876c5037452523576d500f9b0eb0cc3ade919), [the shared-width writer at `193bfc8`](https://github.com/deatuamae67-crypto/GHX---Gods-Hand-Extreme-Chart/commit/193bfc8ff0698697919f7a4af69d23e6282826b1) and the [per-chunk trial](AUTOMATIC.md#how-a-block-is-selected). We checked the [pack list at `138684b`](https://github.com/deatuamae67-crypto/Gods-Hand-of-Principality-And-Demise/blob/138684b7f68138b77ee48140c6555e2cdff98e37/modpacks/packs.txt). The same 14 folders, pinned source revision and [two corpus fingerprints](#keeping-the-final-frame) still applied. The unavailable 8,702,284-byte source was excluded from every build.

On one 9,593-row chart only four of 75 chunks need three bytes per delta. Using two bytes for the remaining 9,088 rows reduced the aligned stream from 28,859 to 19,771 bytes. Zstandard level 19 reduced those streams to 3,245 and 3,125 bytes respectively. The other four streams matched exactly. The complete file took **7,168 → 6,667 → 6,547 bytes**. The other 154 real files matched `193bfc8` byte for byte. Against main, 15 files shrank by **73,287 bytes** in total (11.783%, 0.9583 bits per record after packing, weighted by note count).

We also tested 40 new synthetic inputs of 9,600 records each, separate from the earlier synthetic suite. Start from the [gap fixture](../tests/test_automatic.py) and vary the step and backwards jump in hundredths over (1,500, 100,000), (25, 90,000), (25,450, 150,000,000) and (25, 10,000,000). Advance on every row or every fourth row starting at zero. Add seven times `randrange(jitter)` on each advance, resetting `random.Random(437)` per file, with jitter in 3, 8, 17, 64 and 256. Subtract the jump at row 4,800 and retain two fractional digits, including for negative times. Each input has a duplicate across empty sections. Ten files shrank by **4,189 bytes** in total against `193bfc8`, including four where the shared-width trial had lost. The other 30 were identical.

We used the [same native builds and playback method](#byte-aligned-fractional-timestamps) with three rotating single-worker CLI rounds and 12 paired opens after two warm-ups. Each pair compared the named baseline with the new writer on the same inputs. The two comparisons ran separately on a shared host. Packing CPU is the sum of per-file medians for the three builds. Each open checks the full chart and each batch reads 100,000 seeded positions with all blocks resident.

| Sample and baseline | Complete bytes | Pack CPU (s) | Verified open (ms) | Resident position (ns) |
|---|---:|---:|---:|---:|
| 155 real vs main | 621,964 → 548,677 | 42.114 → 45.690 | 1,471.401 → 1,480.856 | 73.404 → 72.792 |
| 155 real vs `193bfc8` | 548,797 → 548,677 | 44.146 → 45.690 | 1,295.221 → 1,281.247 | 61.460 → 61.392 |
| 40 gaps vs main | 219,902 → 213,830 | 6.001 → 6.630 | 89.825 → 91.861 | 60.235 → 60.733 |
| 40 gaps vs `193bfc8` | 218,019 → 213,830 | 6.434 → 6.630 | 102.787 → 100.868 | 67.059 → 66.305 |

Compared with `193bfc8`, packing used 3.50% more CPU on the real sample and 3.04% more on the gap fixtures. On the changed real file alone, three rounds gave 0.345 → 0.307 s but 12 more gave 0.377 → 0.421 s. In 120 paired opens of this file, verified reading took 3.628 → 3.645 ms and resident access took 63.401 → 63.365 ns. The comparison with main gave 4.086 → 4.081 ms and 74.302 → 72.100 ns.

Repeating in reverse order for 24 pairs changed real opening and lookup by −2.71% and less than 0.01% against main, and +0.54% and −0.41% against `193bfc8`. On the 40 gap fixtures opening was again slower than main (+2.00%). Against `193bfc8`, resident lookup rose 4.47% on the changed real chart and 8.88% on the ten changed gap fixtures in this repeat. We then repeated the same position sequence ten times per open. At one million visits per open we measured 62.695 → 62.625 ns on the real chart (48 pairs) and 64.714 → 64.763 ns on the ten gap fixtures (30 pairs). Timings varied with host load. We found no consistent playback speedup.

The second layout takes less than 64 KiB of extra uncompressed stream data per eligible block, plus temporary copies, compressed packets and compressor workspace. It costs up to one more Zstandard pass. We excluded long streams after a trial on a 70,232-row block increased the LZMA2 timestamp packet from 5,305 to 6,010 bytes. At or above 64 KiB, or without Python Zstandard, the writer still tries only the shared layout. With Zstandard disabled the gap fixture took 7,496 bytes on both Python versions. The existing comparison of grouped offsets still applies. It does not search every combination of individual block widths.

The Python writer saved the same 120 bytes (548,831 → 548,711) and the same 4,189 bytes on the gap cases. We checked source metadata, section boundaries and every record in order, compared the native record streams and ran the independent validator. One and four native workers produced identical bytes. Both native readers also matched all **4,964,658** shuffled positions against the sequential records across 246 blocks, with zero misses and no extra decodes. Cache storage was unchanged at 144,847,312 real and 9,552,593 synthetic bytes. The [resident O(1) lookup](AUTOMATIC.md#looking-up-individual-notes) and linear verification paths are unchanged from `193bfc8`.

As a control we rebuilt the [original 40 synthetic inputs](#exact-decimal-time-bounds) and matched their fingerprint. All three native writers produced byte-identical files totalling 16,235,781 bytes. Both readers checked another 3,755,055 shuffled positions in 78 blocks without a miss or an extra decode. With 12 pairs, verified opening and resident lookup measured 1,042.270 → 1,046.357 ms and 88.885 → 89.016 ns against main, and 882.953 → 874.834 ms and 113.125 → 109.972 ns against `193bfc8`.

## Short fractional timestamp blocks

We compared automatic GHX1 against [main after PR 26](https://github.com/deatuamae67-crypto/GHX---Gods-Hand-Extreme-Chart/commit/752b21d90c11cd2af78b5d2ec872ee98d1ccc106). The [pack list at `fe900c3`](https://github.com/deatuamae67-crypto/Gods-Hand-of-Principality-And-Demise/blob/fe900c3ff47818f746345b42b4f5fa88b50216f2/modpacks/packs.txt) still named the same 14 folders and pinned PulseForge revision. The 139 small and 16 large sources matched their Git blob IDs and [both sample fingerprints](#keeping-the-final-frame). The 8,702,284-byte source with 379,502 notes remained unavailable to both builds. No mod charts are included.

The 155 complete native files saved **9,822 bytes (1.790%)**. Total bits divided by 4,580,658 records fell from **0.9583 to 0.9411**. The 60 smaller files saved 3 to 1,406 bytes apiece. All other 95 were byte-identical. Across all 126 charts of at most 4,096 records, sizes fell from 146,174 to 136,352 bytes. Python saved the same 9,822 bytes across the real sample (548,711 → 538,889).

Only the timestamp stream and its ID 24 directory fields changed in the 60 affected blocks. Before alignment, 46 used fixed-point data with raw LZMA2, eight used ordinary columns with raw LZMA2 and six used fixed-point data with DEFLATE. The new streams had 124,366 bytes before compression, up from 105,738. Whole-byte deltas let Zstandard find matches across rows. The [short-block search](AUTOMATIC.md#how-a-block-is-selected) costs up to two additional level-19 trials, each below 35 KiB of uncompressed data per worker, plus the original directory, compressed candidates and compressor workspace. Each note still has its own delta, including zero.

We also found a lookup discontinuity. A one-block chart of 128 records could require reading 127 preceding lengths while a 129-record chart with summaries needed at most seven. With room in the cache the native reader uses the same eight-row samples for single-block charts from 9 to 128 records. Up to eight rows already meet that bound. The size of the ordinal directory and the bytes on disk are unaffected. See [the multi-block follow-up](#short-blocks-in-resident-multi-block-charts) and [resident O(1) access and fallback costs](AUTOMATIC.md#looking-up-individual-notes).

### Matched measurements

We used [the same Linux toolchain](#byte-aligned-fractional-timestamps). For packing, we alternated four single-worker CLI pairs per input and summed per-file median process CPU seconds. The packing measurements used the final encoder and writer before the lookup change. We checked their object files and every output against the final build. For playback, two processes pinned to the same CPU alternated their own readers and files. After two warm-up pairs we timed 12 pairs of fresh, fully verified opens with the OS cache available, followed by 100,000 `visit_note` calls per open (`mt19937_64` seeded with 437 per chart, modulo note count). Each chart used both orders equally. Open time sums per-chart median thread CPU times. Position time is the median of the per-chart medians. Subsets overlap.

| Inputs | Complete bytes | Pack CPU (s) | Verified open (ms) | Resident position (ns) |
|---|---:|---:|---:|---:|
| 155 real | 548,677 → 538,855 | 55.898 → 54.899 | 1,480.583 → 1,395.131 | 64.861 → 63.789 |
| 60 smaller real files | 79,976 → 70,154 | 4.154 → 4.344 | 27.626 → 26.297 | 61.234 → 61.061 |
| 10 real with 9–128 records | 5,346 → 5,287 | 0.191 → 0.216 | 2.326 → 2.305 | 308.376 → 64.771 |
| 40 short synthetic | 111,090 → 110,636 | 2.095 → 2.311 | 25.814 → 25.812 | 74.999 → 65.407 |
| 12 synthetic with 9–128 records | 6,120 → 6,120 | 0.261 → 0.265 | 2.483 → 2.302 | 383.822 → 66.939 |
| 5 mixed offset cases (24 pairs) | 13,097 → 13,095 | 2.734 → 2.895 | 35.002 → 35.837 | 70.371 → 72.548 |

The 10 real single-block charts with 9–128 notes gained 277 to 292 bytes of cache charge each, **2,785 bytes** across all 155 (144,847,312 → 144,850,097). Median resident lookup on those ten fell by 79.0%. Repeating the same position sequence five times per open in 12 reversed pairs measured 270.363 → 59.952 ns on that subset. The 12 corresponding synthetic cases cost 307 to 322 extra bytes each and measured 330.115 → 59.062 ns over 24 reversed pairs. Only one of the ten real files also shrank, from 692 to 633 bytes.

In 24 reversed pairs the real sample measured 1,262.564 → 1,260.291 ms for verified opening and 62.769 → 62.871 ns per position. Opening the ten smallest eligible charts took 2.483 → 2.624 ms (+5.67%) while lookup fell from 326.404 to 64.797 ns. On the 60 smaller files verified opening fell 1.54% and lookup rose 1.17%. The 40 short synthetic cases measured −1.74% and −7.32% respectively. In the first real comparison the 86 files with neither a byte change nor an extra summary also opened 5.80% faster, so we cannot attribute the aggregate open-time difference to the new code. The gain that repeated was resident lookup on short single-block charts. On the five offset cases the first run measured +2.39% for verified opening and +3.09% for lookup. With the file order reversed and 48 pairs of 500,000 visits, the differences were +0.54% and −0.40%.

Packing the 60 changed real files took 4.56% more CPU. The full real sample varied from +1.18% in a preliminary run with identical output to −1.79% here. The 40 short synthetic cases cost 10.31% more to pack, including +32.97% on the three that shrank. The writer now compares [one extra offset table](AUTOMATIC.md#counting-the-compressed-offsets) when both short and long ID 24 improvements shift later offsets. In an earlier trial, reducing a short packet by one byte could increase the complete file size. Three of five mixed archives grew by one to four bytes. Keeping the earlier long-only timestamp choice restored all three. Two others saved one byte each. This comparison groups earlier packets and does not search every subset. Nine further combinations with ID 8 matched the smallest of the four priced layouts in both writers.

### Synthetic inputs and checks

For the 40 short cases use [`fractional_chart`](../tests/test_automatic.py) with 94, 127, 128, 129, 255, 513, 1,536, 4,095, 4,096 and 4,097 rows, including a duplicate across empty sections. Reset `random.Random(437)` and the integer coefficient 27182818284590452 for each file. Use ten fractional digits, lane `i % 4`, zero sustain and each of the following updates before emitting row `i` from zero.

- Add `150000000100 + 7 * rng.randrange(17)` and subtract `10**14` at `i == rows // 2`.
- Add `123456789012 + 19 * rng.randrange(23)`.
- Add `123456789012 + rng.randrange(10**10)`.
- Only at multiples of four, add `123456789012` plus `rng.randrange(10**10)` at multiples of 12 or `i % 3` otherwise.

The [source fingerprint](#selection) was `ea5d162d86589498b63e26b30282a4d590d0993d8a3ac2846117cfab67bfe848`. Only the second pattern at 1,536, 4,095 and 4,096 rows shrank, by 454 bytes in total in both writers. The other 37 were identical. Without Zstandard, Python matched main byte for byte on these 40 inputs and the 60 real charts that shrank with Zstandard. The [original 40 synthetic controls](#exact-decimal-time-bounds) matched their source fingerprint. All 16,235,781 archive bytes were unchanged. In 12 pairs, verified opening took 1,198.943 → 1,221.287 ms (+1.86%) and resident positioning took 206.813 → 195.999 ns. Two controls gained one summary each.

We checked metadata, section numbers and every record in order against the sources, compared the native record streams and ran the independent validator. One and four native workers produced identical bytes on the real sample and both sets of 40 synthetic inputs. Across those inputs and the five offset cases, both readers matched **8,440,351** shuffled positions against the sequential records in 341 blocks with zero misses and no extra decodes.

### Short blocks in resident multi-block charts

The [first short-block reader](https://github.com/deatuamae67-crypto/GHX---Gods-Hand-Extreme-Chart/commit/1c2d969d776b409a0115726081af41be598cb6dc) still scanned up to 127 preceding lengths in a short block when another block was present. Waiting for all blocks to fit before sampling avoids displacing any of them. A first trial parsed the timestamps twice and raised verified opening time by 18% on the 18 synthetic multi-block inputs with up to 128 rows per block. The retained version reuses verified extrema and scans only lengths.

We checked the [pack list at 7084dcf](https://github.com/deatuamae67-crypto/Gods-Hand-of-Principality-And-Demise/blob/7084dcf028924373e0ba045d1dad3d8cb71b22f2/modpacks/packs.txt) and reproduced the [139-source fingerprint](#selection). We ran native automatic GHX1 at the default block size and repeated the 126 inputs of at most 4,096 notes with a 4,096-byte block target to exercise short tails. This smaller target increased total storage. The default stays at 2 MiB.

The table compares [main at e50089e](https://github.com/deatuamae67-crypto/GHX---Gods-Hand-Extreme-Chart/commit/e50089e468871d0eeb59731d5a189ced2d4fc9e5) with the full PR. Each row uses the same inputs and block target on both sides. The 80-chart subset has at least two blocks and at least one with 9 through 128 records.

| Inputs | Complete bytes | Verified open (ms) | Resident lookup (ns) |
|---|---:|---:|---:|
| 139 real, default | 276,005 → 266,183 | 108.027 → 106.812 | 36.701 → 36.166 |
| 126 real, 4 KiB | 196,811 → 190,878 | 26.033 → 26.678 | 54.274 → 43.429 |
| 80 of those 126 | 137,424 → 133,269 | 17.426 → 17.796 | 63.340 → 44.307 |
| 49 synthetic | 98,039 → 97,831 | 91.613 → 93.272 | 46.821 → 41.179 |

To isolate the reader change we also compared against `1c2d969`. All 314 archives were byte-identical to that revision. Across the 80 charts the 87 new summaries consumed 24,204 extra cache bytes in total, with the same ordinal directory size. Lookup fell from 65.002 to 44.914 ns and from 62.756 to 44.962 ns in reverse file order. Verified opening went from 17.930 to 18.044 ms and from 18.042 to 17.696 ms. On the 139 default real inputs no additional multi-block summaries applied. Against main, opening the 126 smaller-target archives cost 2.48% and 3.94% more in the two runs. Their lookup improved by 19.98% and 18.81%.

We used GCC 14.2 at `-O3` on Linux. For each file two processes on one CPU alternated two warm-up pairs and 12 timed pairs, balancing order. Each fresh verified open was followed by 30,000 cached visits. A per-file `mt19937_64(437)` shuffled all ordinals for a separate audit before drawing positions modulo the note count. Open time sums per-file median thread CPU times. Lookup reports the median of the per-file medians. Both readers checked every shuffled section and note byte string against sequential decoding, with no misses or extra decodes. Across the 314 cases we verified 711,859 records in 645 blocks against the sources, checked metadata and the independent validator, and compared one and four workers on all 150 multi-block cases. Compared with main, 149 files shrank and 165 were identical.

On all 101 cases with eligible short blocks in multi-block files we repeated starts and sustain-overlap queries at five cache budgets. They returned the same counts with full storage, one byte less, just enough for the original blocks and summaries, one byte below that and zero. The first three budgets retained every block. The independent Python pack comparison on the 126 real inputs at 4 KiB went from 196,920 to 190,986 bytes. The Python synthetic totals matched the native ones.

The synthetic controls use [short_time_notes](../tests/test_automatic.py) with five choices. The 13 single-block inputs use `fractional_chart` with 8, 9, 65, 94, 127, 128, 129, 255, 513, 1,536, 4,095, 4,096 and 4,097 rows. For 8, 9, 63, 94, 127, 128, 129, 255, 1,024 and 4,096 rows we also used two or five explicit copies in one section and five across a section break, with a duplicate at one third of each group and the block target set to one group's framed length. Six more default inputs fill the first 2 MiB block with string-extended notes. The pairs of block row counts are (8, 9), (9, 128), (127, 127), (128, 128), (129, 128) and (128, 129).

### Timestamp strides in single-block files

We compared [main at 0e198d0](https://github.com/deatuamae67-crypto/GHX---Gods-Hand-Extreme-Chart/commit/0e198d02591a6de12e447bb3664f7e4d8cb06aaf) with the [automatic single-block search](AUTOMATIC.md#how-a-block-is-selected). The [God's Hand pack list at 4abb1a6](https://github.com/deatuamae67-crypto/Gods-Hand-of-Principality-And-Demise/blob/4abb1a685b1b0d726a36fa160b9f50d71cbb4b39/modpacks/packs.txt) still points to the same 14 folders and PulseForge revision. The 139 valid sources matched the [fingerprint above](#selection). We repeated the 126 inputs of up to 4,096 notes with a 4 KiB block target. The 58 synthetic inputs combine the [49 controls](#short-blocks-in-resident-multi-block-charts) with all nine [fractional_cases](../tests/test_automatic.py), including the backwards jump at row 4,097.

| Inputs | Complete bytes | Pack CPU (ms) | Verified open (ms) | Cached position (ns) |
|---|---:|---:|---:|---:|
| 139 real, default | 266,183 → 265,075 | 8,539.4 → 8,762.5 | 108.809 → 108.773 | 37.148 → 37.062 |
| 13 that shrank | 22,586 → 21,478 | 571.2 → 598.0 | 3.798 → 3.713 | 36.642 → 36.825 |
| 126 real, 4 KiB | 190,878 → 190,878 | 4,658.0 → 4,669.7 | 27.636 → 27.545 | 44.355 → 44.501 |
| 58 synthetic | 124,828 → 124,623 | 2,827.8 → 2,975.6 | 100.626 → 99.560 | 42.029 → 41.924 |

Twelve real inputs saved 233 bytes by keeping the first chunk's width throughout. One 4,680-row file went from 6,137 to 5,262 bytes. Its ordinary raw LZMA2 time packet took 4,911 bytes. The fixed-point Zstandard packet used 4,035 bytes plus one extra byte in the directory. All other real files were byte-identical. The Python writer saved the same 1,108 bytes (266,206 → 265,098) and matched the synthetic totals. No archive grew.

Packing the default real sample used 2.61% more CPU time. The 4,680-row file cost 96.6 → 111.5 ms. The two synthetic wins cost 48.6 → 66.2 ms for 195 bytes saved at 4,097 rows, and 136.5 → 173.1 ms for 10 bytes at 9,203 rows (period 12). The uniform stream adds less than 64 KiB of input plus temporary copies and codec workspace. An eligible ordinary column above 4,096 rows can now pay for up to three level-19 trials, including the shared and local widths. The writer compares complete ID 24 directories and decodes the winner. The sole offset stays at byte 8. The other four streams and stored manifest bytes matched for every changed file.

The reader and ordinal index are unchanged. The default sample's total open time varied from 1.81% faster to 1.43% slower across three runs. On the 13 smaller archives the open totals fell in all three runs, although some files took longer. For example, the 649-row file took 0.434 → 0.449 ms. Another 48 pairs on the 13 with 100,000 visits per open gave 3.836 → 3.730 ms and 37.085 → 37.238 ns. We draw no general speedup conclusion. The resident index and cache used the same bytes on each side.

We used Linux, GCC 14.2 at `-O3` and Zstandard 1.5.7. Pack times sum per-file median process CPU times from alternating single-worker CLI pairs (12 pairs for changed files, four otherwise). We ran the [resident benchmark above](#short-blocks-in-resident-multi-block-charts) three times, reversing file order on the second pass and reshuffling on the third. Each pass used two warm-up pairs and 12 timed pairs per input on one CPU, with 30,000 cached visits after each fresh verified open. The table takes the median of the three per-file medians, then sums open times and takes the median lookup time across each group.

Across all 323 cases, 766,587 records and 654 blocks, both native readers decoded both writers' archives from each revision. We checked each ordered record against the source, including decimal tokens and section indices, checked the section skeleton and ran the independent validator. Native output matched with one and four workers. Every shuffled ordinal returned exactly one matching row, with no extra decodes, misses or evictions. All 150 multi-block cases were byte-identical across revisions.

### Regression checks at the single-block limit

The [native writer test](../tests/native_writer_conformance.py) checks the two timestamp changes separately. The 4,097-row case still passed when we disabled just the uniform stride in a local test build. That omission lost 233 bytes across 12 real files. The new 512- and 1,024-row cases are below the ordinary-column cutoff. At least one must beat the isolated encoder when the complete chart fits exactly. Reducing the target by one byte must move just the final note into a second block and keep the first packet within the existing offset choices. The test rejected both the disabled stride and a second build that enabled it on non-final blocks.

We repeated the comparison against `0e198d0` using [the pack list at 9857883](https://github.com/deatuamae67-crypto/Gods-Hand-of-Principality-And-Demise/blob/98578839ebf1da2fab1ffae6d5595440eb71be04/modpacks/packs.txt). Both [source fingerprints](#selection) matched. The default real sample now includes the 17 large charts, giving 4,960,160 notes in 156 files. All 69 blocks of those 17 used the existing multi-block path. Their complete archives remained byte-identical at 296,436 bytes in total. Both native writers rejected the invalid two-field input without publishing a file.

| Inputs | Complete bytes | Pack CPU (ms) | Verified open (ms) | Cached position (ns) |
|---|---:|---:|---:|---:|
| 156 real | 562,619 → 561,511 | 31,242.7 → 31,380.0 | 850.964 → 848.287 | 41.577 → 42.097 |
| 73 synthetic | 165,538 → 164,896 | 3,945.9 → 4,113.5 | 143.255 → 142.396 | 47.792 → 49.602 |
| 30 at the exact framed size | 72,141 → 70,391 | 1,567.9 → 1,722.5 | 18.356 → 18.392 | 41.454 → 41.422 |
| Same 30 with one byte less | 74,517 → 74,517 | 1,545.9 → 1,549.5 | 16.402 → 17.059 | 42.414 → 41.412 |
| Same 30 with one byte more | 72,141 → 70,391 | 1,557.6 → 1,726.2 | 17.007 → 16.921 | 40.654 → 40.477 |

The last three rows repeat inputs from the first two. We took the 13 real and two synthetic wins from the earlier run plus 15 synthetic cases at and one row either side of 256, 512, 1,024, 4,096 and 9,351. The first three groups use the new test pattern. The 4,096 group also subtracts 1,458,990 every 223 rows including row zero. The last group starts at `10**15`, adds `173 + 3 * rng.randrange(23)` per row, adds one more if divisible by ten and prints one fractional digit. Each input resets `Random(437)` and uses the same lane and section pattern. At 9,351 rows the uniform stream reaches exactly 65,536 bytes including tags and is excluded.

We used the preceding timing method with six packing pairs for changed files and four for the rest. No file grew. The 13 smaller real files took 719.7 → 772.1 ms to pack. Verified opening for all real files ranged from 3.11% faster to 2.87% slower across the three passes. The large files alone gave 152.35 → 169.55 ns per cached position despite identical bytes. Repeating with the same baseline reader on both sides and 100,000 visits per open gave 97.29 → 96.09 ns on those files and 39.09 → 39.12 ns on all 156. Cache and ordinal storage charges matched in every case.

Extra compression can be expensive even when it loses. At 9,350 rows packing took 43.16 → 68.48 ms with no size change. We also tested a possible shortcut that would skip a uniform stream more than twice as long as the shared layout. Ten additional synthetic counterexamples would lose 1,871 bytes of savings, so the encoder retains the existing 64 KiB limit.

Both native readers matched the source sections and ordered record bytes in all 319 cases. We checked the chart skeletons, independent decoding and one versus four workers on the branch. All 85 multi-block outputs matched the baseline. Shuffled visits covered 5,361,380 positions per revision including the repeated inputs. For the 22 distinct smaller files, five cache budgets from zero through full residency also matched source-based decimal start and sustain-overlap queries.

## Section headers in the GHXD manifest

Against [main after PR 22](https://github.com/deatuamae67-crypto/GHX---Gods-Hand-Extreme-Chart/commit/f7576714d8f5963d9363d7b72ac5e5060ee6083a), the [additional DEFLATE trial](AUTOMATIC.md#metadata-compatibility) saved **1,343 bytes (0.206%)** on complete native files. The 54 smaller archives retained byte-identical physical blocks, offsets and expanded manifests. The other 102 files were identical throughout. Stored manifest payloads went from 57,517 to 56,174 bytes. A separate comparison of the Python writers went from 651,580 to 650,250 bytes, with 56 smaller files and 100 identical files.

| Native sample | Notes | Main bytes | New bytes | Smaller | Identical |
|---|---:|---:|---:|---:|---:|
| Default | 575,525 | 309,929 | 309,460 | 37 | 102 |
| Large | 4,384,635 | 341,612 | 340,738 | 17 | 0 |
| All real charts | 4,960,160 | 651,541 | 650,198 | 54 | 102 |
| Synthetic | 1,475,041 | 638,801 | 638,797 | 3 | 15 |

The extra encoding pass ran on 151 real manifests. Four tied the first GHXD candidate and 93 were larger, so the writer discarded those trials. The worst additional compression time was 1.19 ms on one chart. The sum was 16.80 ms of thread CPU time across the sample, using the median of 15 isolated trials per manifest on a shared Linux host. The extra stream is temporary and uses the existing 1 MiB input limit.

### Playback checks

Both native builds used GCC 14.2, C++17, `-O3`, zlib 1.3.1 and Zstandard 1.5.7. Each build packed the same sources and read its own output. Three alternating rounds on one CPU gave the following sums of per-chart medians, except for the median across charts for resident lookups. Each process measured seven fresh opens or seven batches of 100,000 seeded lookups.

| Measurement | Real main | Real new | Synthetic main | Synthetic new |
|---|---:|---:|---:|---:|
| CLI pack (s) | 26.153 | 26.142 | 5.844 | 5.714 |
| Verified open (ms) | 1,238.657 | 1,198.227 | 411.286 | 425.936 |
| Full scan (ms) | 826.418 | 793.082 | 324.155 | 333.248 |
| Warm window (µs) | 521.859 | 527.518 | 37.998 | 43.007 |
| Resident ordinal lookup (ns) | 47.798 | 50.149 | 75.049 | 77.308 |

Real cached lookups rose 4.92% and synthetic verified opens rose 3.56% in this run. Other jobs shared the host. The two builds produced identical reader benchmark binaries. A separate single-process check alternated the two archives ten times after warm-up, measuring thread CPU time with 100,000 visits per open. On the real charts the aggregate open went from 987.054 to 996.161 ms and the median lookup from 46.210 to 46.570 ns.

The large sample showed substantial variation. A repeat with `--large --rounds 3 --ordinals` measured 97.47 versus 112.08 ns per cached visit. Twelve additional rounds of the ordinal benchmark alone, swapping launch order on each pair, measured 99.34 versus 103.47 ns. The candidate had a lower median in seven rounds and a higher median in five. These timings do not establish a playback speedup.

We checked all 174 native archives against their sources with the reference reader and independent validator. Both native readers returned the same ordered record bytes. A shuffled walk compared section and JSON bytes at every candidate position against sequential decoding. All 6,435,201 visits hit the cache without another block decode. [O(1) position lookup](AUTOMATIC.md#looking-up-individual-notes) still requires the ordinal directory and resident blocks with summaries. Verification reads the entire chart.

### Synthetic coverage

Three two-block cases isolate the effect of the second offset on the compressed manifest. Each has 99,493 explicit records. For each (seed, BPM) pair `(35, 93)`, `(200, 120)`, `(422, 120)`, initialize Python's `random.Random(seed)`, draw 51 lanes using `randrange(8)` and use `[125*i + rng.randrange(2), lanes[i % 51], 0]` for the first 99,365 rows. Append 64 sections of two notes each, with `[125*i, i % 4, 0]` for the last 128 rows starting again at zero. Use song name `sample`, alternating `mustHitSection` starting false and four beats for each added section. Complete sizes fell from 16,618 to 16,616, 16,816 to 16,815 and 16,803 to 16,802 bytes. The other 15 cases cover repeated records, empty sections, fractional and unordered times, nested metadata, and counts around 128, 4,096, 8,192, 65,536 and 131,072.

## Automatic lane compression

The baseline is [main after PR 21](https://github.com/deatuamae67-crypto/GHX---Gods-Hand-Extreme-Chart/commit/4cf43c6d0dbd9df25cb939f4ce5c3cb8faa98524). The [bounded lane search](AUTOMATIC.md) saved **1,080 bytes (0.35%)** across the 139 complete native archives. Of these, 72 shrank and 67 were byte-identical. The largest saving on a single file was 159 bytes. The 91,510-note archive fell from 11,327 to 11,280 bytes (0.986 bits per note). Separately, the Python writer went from 311,065 to 309,984 bytes, also with 72 smaller and 67 identical files.

The native comparison used GCC 14.2, C++17, `-O3` and Zstandard 1.5.7 on a shared Linux host, with both builds pinned to the same CPU. Use the reproduction command below with `--rounds 5 --ordinals`. Each build read its own output. Times are sums of per-chart medians across five alternating rounds except for ordinal lookup, which is the median across charts.

| Measurement | Main | Lane search |
|---|---:|---:|
| Complete GHX1 files (bytes) | 311,009 | 309,929 |
| CLI pack (s) | 7.835 | 8.092 |
| Verified open (ms) | 126.335 | 125.651 |
| Verified open through first window (ms) | 126.743 | 126.065 |
| Full record scan (ms) | 91.141 | 91.567 |
| Warm window query (µs) | 281.472 | 281.153 |
| Resident ordinal lookup (ns per note) | 36.325 | 36.383 |

The cost was 3.28% more native pack time. Full scans took 0.47% longer and cached lookups took 0.16% longer. The reader is unchanged and small timing differences on a shared host do not establish a speedup. Individual opens varied more. For example, the 4,680-note chart saved 35 bytes but its verified open rose from 1.114 to 1.266 ms. Both builds reported 19,104,841 cached bytes, 184 first-window matches and 6,178 matches across all windows.

An early version let a smaller lane skip the stronger whole-column trial. This enlarged the 194,314-note file by 10 bytes. Running the whole-column trial unconditionally on eligible inputs added substantial pack time on synthetic chords. The final policy keeps the original trial budget and the 25,518-byte archive. Only the winning lane representation can receive one extra Zstandard trial.

### Synthetic checks

Seven synthetic charts with 1,106,000 individual notes used the same five-round comparison. Their complete sizes totaled 730,061 and 730,043 bytes. The repeated lane case shrank from 4,829 to 4,811 bytes. The other six were byte-identical. Verified opens totaled 130.783 and 129.592 ms, scans 84.468 and 84.326 ms and median cached lookups 42.402 and 41.273 ns. The three 300,000-note inputs follow the [existing recipe](AUTOMATIC.md#reproduce-the-synthetic-inputs). The 26,000-note input uses the jitter-2 fixture from `test_lane_refinement_preserves_whole_column_search` in a single section at 120 BPM.

Three additional 60,000-note cases used 120 BPM. In each, split after 20,000 notes, insert an empty section, and set `meta` to true in the last section. Index rows from zero and reset Python's `random.Random(437)` for each case.

- Duplicates use `[33,7,0,"tap"]` except at multiples of 29, which use `[-7,6,9,null]`.
- Fractional times use `(i % 2000) / 8`, a lane from `rng.randrange(8)` and zero hold.
- Sparse holds use `12 * (i // 3)`, a lane from `rng.choice([3] * 9 + [2, 7])` and a hold of 125 at multiples of 41, zero elsewhere.

The reference reader checked ordered records, sections and metadata against the sources. The independent validator and both native readers accepted the archives. A separate local check visited every candidate ordinal in shuffled order against the sequential reader, comparing section and exact JSON bytes. All 1,681,525 visits hit resident blocks without another decode. [Constant-time access](AUTOMATIC.md#looking-up-individual-notes) requires the ordinal index, block summaries and decoded blocks in memory. Full verification still reads every record.

## Historical results after PR 21

The following measurements compare PR 21 with [GHX after PR 20](https://github.com/deatuamae67-crypto/GHX---Gods-Hand-Extreme-Chart/commit/a027d54a6e797cc9dcdbe9d441e029e1ea589568).

The complete GHX1 files shrank from 336,001 to 311,009 bytes, a saving of 24,992 bytes (7.44%). Ten shrank and 129 stayed the same size. This is 4.32 bits per note including metadata, checksums and indexes. The original JSON sizes include whitespace, so comparisons between GHX builds are more informative than the 79.41× source ratio.

| First pack containing the source | Charts | Notes | Previous bytes | New bytes |
|---|---:|---:|---:|---:|
| charts feitos no flp | 1 | 7 | 381 | 381 |
| drive-2026-08-22-evil-tsukareta-b-side | 57 | 70,924 | 103,199 | 100,359 |
| drive-2026-08-22-evil-unfairness | 8 | 1,856 | 7,430 | 7,430 |
| drive-loose-charts-2026-08-01 | 6 | 220,212 | 92,005 | 77,636 |
| drive-pack-disable-sustains-legacy | 62 | 23,887 | 65,585 | 65,585 |
| drive-pack-files | 3 | 59,645 | 31,545 | 27,925 |
| js-engine-dorklysonic | 1 | 4,680 | 6,175 | 6,175 |
| pulseforge-created | 1 | 194,314 | 29,681 | 25,518 |

Difficulty comes from a recognized filename suffix, optionally followed by a numeric copy suffix. Unmarked files have no inferred difficulty.

| Filename category | Charts | Notes | Previous bytes | New bytes |
|---|---:|---:|---:|---:|
| Easy | 38 | 10,396 | 33,205 | 33,205 |
| Hard | 49 | 245,738 | 180,800 | 164,056 |
| Insane | 1 | 43,350 | 6,657 | 6,192 |
| Unmarked | 51 | 276,041 | 115,339 | 107,556 |

### Timing

Both native tools used GCC 14.2, C++17 and `-O3` on a shared Linux host. The builds alternated first position for three rounds per chart, each reading its own output. The table sums per-chart medians except for the last row, which reports the median of the per-chart medians. Timings depend on the machine, library versions, OS cache and workload.

| Measurement | Previous | New |
|---|---:|---:|
| CLI pack including process startup (s) | 7.72 | 8.88 |
| Verified open through first 100 ms window (ms) | 293.33 | 134.74 |
| Full record scan with no visitor (ms) | 220.36 | 100.32 |
| Warm window query, sum of chart medians (µs) | 1079.45 | 286.34 |
| Resident lookup by ordinal (ns per note) | 40.74 | 38.83 |

Each window process samples seven fresh readers. The first window starts at the floor of the first physical timestamp. The next 31 start one second apart on the same reader. Both builds counted 184 first-window matches and 6,178 across all windows. The ordinal process times seven batches of 100,000 pseudorandom requests after verified open. Its visitor consumes only the JSON length. [Constant-time lookup](AUTOMATIC.md#looking-up-individual-notes) requires the ordinal directory and resident data with summaries. Validation still processes the full archive.

The largest opening gain came from `corrosion.json` (194,314 notes), where most notes have a fourth field of `null`. Its first window went from 169.63 to 41.29 ms. Stronger compression has a cost. On `kuwura-seru-hard.json`, size fell from 23,847 to 19,307 bytes while the scan went from 4.55 to 5.81 ms.

In a separate seven-round check, all 22 earlier fixtures produced byte-identical archives (714,849 bytes). For the five large synthetic charts, total open through first window moved from 117.51 to 123.14 ms and scans from 82.88 to 85.36 ms.

### Historical profiles and block sizes

Separate runs used the new reader on both sides, with the [existing profile comparison settings](AUTOMATIC.md#comparing-automatic-playback-with-historical-profiles). For the same 139 charts, `fast` used 3,429,034 bytes against 311,009 for automatic. In three alternating rounds the total verified open through first window was 120.14 ms for fast and 136.84 ms for automatic. Warm window medians summed to 0.287 and 0.286 ms respectively.

The two largest charts were also encoded with `absolute`. This small comparison used five alternating runs per file. The times include verified opening and the first window.

| Chart | Absolute bytes | Auto bytes | Absolute ms | Auto ms |
|---|---:|---:|---:|---:|
| corrosion.json | 18,579 | 25,518 | 69.82 | 43.87 |
| illusory-hard-1.json | 10,504 | 11,327 | 18.57 | 17.24 |

The default automatic file for `illusory-hard-1.json` reached 0.990 bits per note across 91,510 records. Separately, a block sweep with the existing `--optimize-blocks` option from 1 MiB to 2.5 MiB in steps of 128 KiB selected a target of 2,228,224 bytes for `corrosion.json`. Its archive then used 24,116 bytes, or 0.993 bits per note. The sweep does extra packing work and is excluded from all default figures. These measurements include all framing and metadata after compression. Each original note still has an individual record.

## Reproduce

Use two checkouts of GHX. In each, [build the native tools](../native/README.md) in Release mode and compile the two standalone benchmarks against that checkout's library. For example, on Linux with the codec development packages installed, run the following in each checkout.

```sh
for kind in window ordinal
do
  g++ -std=c++17 -O3 -Inative/include native/tests/${kind}_benchmark.cpp \
      build/native/libghx_native.a -lz -lzstd -lbz2 -llzma -lcrypto -pthread \
      -o build/native/${kind}-benchmark
done
```

For the ID 8 comparison use GHX at `0b52d57` as the baseline. For the GHXD comparison use `f757671`. Run once as shown and once with `--large` and a separate output file. For the historical lane comparison use `4cf43c6` and `f757671` with five rounds. For the earlier comparison use `a027d54` and `4cf43c6` with three rounds. Use the linked pack list and mod revision with the original Git blob bytes, without newline conversion or LFS expansion. Supply the directories containing `ghx-native`, `window-benchmark` and optionally `ordinal-benchmark`. From the proposed checkout run the following.

```sh
python -m pip install -r requirements-codecs.txt
python mod_chart_benchmark.py --packs "$GODS_HAND/modpacks/packs.txt" \
    --mods "$PULSEFORGE/mods" --baseline "$OLD_GHX/build/native" \
    --candidate build/native --rounds 3 --ordinals > results.json
```

Check the fingerprint before comparing scores. Removing `--ordinals` skips the resident lookup benchmark. The script reads the local sources, uses temporary archives, and writes JSON to stdout. It compares each candidate with its source through the reference reader, decodes it with the independent validator, checks the previous and current native readers against the previous ordered record bytes, and compares window counts. A missing pack may change the corpus. No chart is fetched or uploaded by the script.
