# Shared exact record dictionary research (v0.80)

Hypothetical tag 37; **not a production codec**. Two-pass bounded
training ranks exact section+note (mode 0) or note-only (mode 1)
keys by the number of source blocks containing them, then record
frequency, then byte order. Admission is first-seen with 16384
candidate entries and 4 MiB charged key bytes per mode (not a total
RSS bound). Only keys seen in two or more blocks qualify. Candidate
banks have up to 16, 256 or 4096 entries, 1 MiB decoded bank limit.
No optimality claim. A block must be completely covered or retains
its original codec; partial coverage and literal escapes are not
implemented.

Proposed bank prelude after the ordinary eight-byte header:
GXD1, u8 mode, u8 byte codec, u32 raw length, u32 stored length,
32-byte raw SHA-256, stored bank. Decoded bank u32 count followed
by u32 length + exact bytes for each entry. Block payload u8 byte
codec, u32 decoded length, compressed body: u32 row count,
optional explicit u32 section per row, one bit-packed ID per row
(width max(1, ceil(log2(bank entries))), little-endian, zero pad).
Raw, DEFLATE, raw LZMA2 compete including all framing. Two
independent bounded inverses verify bank and exact block bytes.
No frame references or run-length substitution. Ordinary byte
compression may compress repeated ID sequences as usual.

The gate independently validates current native Absolute source
archives, builds bounded candidate banks from the physical blocks,
and evaluates every covered block. CountingSink charges the entire
bank prelude, compact frame headers/hashes, relocated offsets,
page bytes, ordinary/grouped directory, root and footer. Only
strictly smaller complete hypothetical layouts beat the unchanged
real source archive. Header/footer sizes assume a hypothetical
future extension with unchanged fixed framing lengths; these
counted layouts are not readable GHX files and are never published.
No new official revision or tag. Recheck the ordered record digest
on both passes and source fingerprint before/after. Tests cover
both bank modes, padding, corruption, uncovered records and full
size accounting. CI compares 20k notes at 64 KiB targets and 100k
at 256 KiB, including a deliberately repeated 64-record vocabulary.
These are synthetic inputs, not evidence for actual record charts.
CI pending; no compression gain claimed. External eligibility
remains unassessed.

## v0.81 results and follow-up

The shared dictionary gate passed. At fixed small block targets it reduced 20k identical notes from 946 to 834 B and repeated vocabulary from 84974 to 19261 B; 100k identical from 1197 to 1014 B and repeated vocabulary from 161982 to 79584 B. Other cases tied. These are hypothetical complete serialization sizes, not actual new GHX files or global optimum comparisons. See [PARTIAL_RECORD_DICTIONARY.md](PARTIAL_RECORD_DICTIONARY.md) for literal escapes and expanded target comparison.
