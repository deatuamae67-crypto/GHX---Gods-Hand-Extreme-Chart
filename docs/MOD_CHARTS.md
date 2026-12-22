# God's Hand mod charts

This offline benchmark compares the default native pack command and the corresponding readers against [GHX after PR 20](https://github.com/deatuamae67-crypto/GHX---Gods-Hand-Extreme-Chart/commit/a027d54a6e797cc9dcdbe9d441e029e1ea589568). The input is a sample from the [God's Hand pack list](https://github.com/deatuamae67-crypto/Gods-Hand-of-Principality-And-Demise/blob/b5ab1e88c798d59f4937ee10cf60744d60888fe0/modpacks/packs.txt) and its pinned [PulseForge revision](https://github.com/deatuamae67-crypto/Pulseforge-C--OSS/tree/9565eaf075b38664bb49502700ded1e09a5616c1/mods). No chart files are included here.

## Selection

Use the 14 plain folder entries. Drive-only and local packs are outside this sample. Look for JSON under a directory named `data` or `charts`, excluding `events.json`. Keep files from 146 through 6,000,000 bytes. This is a sampling limit for the available source files. It excludes small Git LFS pointers and very large files. It does not impose a new GHX limit.

Keep the first path in sorted order per source SHA-256, so aliases across packs only count once. Of 142 distinct eligible files, 139 contained valid, nonempty Psych charts. The backup `ingratiating-backup-easy-1.json` had no notes, `ridge.json` had trailing data and `smash.json` had an invalid note. The benchmark lists exclusions and fails on a pack or decode error for an accepted input.

The selected sources total 24,697,480 bytes and 575,525 individual notes. The corpus fingerprint is SHA-256 of the concatenated, sorted lowercase source SHA-256 strings with no separators.

```text
a689ea9548f306ce0285cf59f10a4f049ac4a3debcde242ae32489e9b98ee63d
```

## Results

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

## Timing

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

## Historical profiles and block sizes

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

Use the two source revisions linked above with the original Git blob bytes, without newline conversion or LFS expansion. Supply the directories containing `ghx-native`, `window-benchmark` and optionally `ordinal-benchmark`. From the proposed checkout run the following.

```sh
python -m pip install -r requirements-codecs.txt
python mod_chart_benchmark.py --packs "$GODS_HAND/modpacks/packs.txt" \
    --mods "$PULSEFORGE/mods" --baseline "$OLD_GHX/build/native" \
    --candidate build/native --rounds 3 --ordinals > results.json
```

Check the fingerprint before comparing scores. Removing `--ordinals` skips the resident lookup benchmark. The script reads the local sources, uses temporary archives, and writes JSON to stdout. It compares each candidate with its source through the reference reader, decodes it with the independent validator, checks the previous and current native readers against the previous ordered record bytes, and compares window counts. A missing pack may change the corpus. No chart is fetched or uploaded by the script.
