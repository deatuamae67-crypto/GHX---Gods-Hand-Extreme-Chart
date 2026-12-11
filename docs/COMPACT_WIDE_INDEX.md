# v0.109 — compact wide alphabet checkpoints (research tag 50)

Tag 50 preserves the tag-49 28-byte header, frequency representation,
dictionary and entropy stream byte-for-byte. The only wire change is
the checkpoint table. The tag-49 reader was refactored to expose
checkpoint parsing and lookup hooks; its original wire format and
exact extent checks are preserved.

If the checkpoint count floor((rows-1)/stride) is zero, the index is
empty. Otherwise two adaptive columns encode state and stream offset
minus four. Each has a u8 mode and u8 width, little-endian packed
unsigned values, zero high padding:
0: absolute values;
1: u32 minimum plus residuals;
2: i64 origin, i32 slope, residuals;
3: u16 vocabulary size, sorted unique u32 vocabulary, packed IDs.
Width zero is allowed for constant metadata only. The encoder chooses
the shortest complete representation with deterministic byte tie
breaking. The candidate gate requires a strict complete payload gain.
The column reader extracts at most five bytes per value, validates
bounds and does not expand the checkpoint array during normal lookup.
The verified view checks every checkpoint against sequential rANS,
then queries execute at most the stride number of symbol transitions.
The independent inverse reconstructs the exact tag-49 wire and raw
records during validation. No changes to note order, multiplicities,
duplicates or the number of entropy transitions.

## Local validation

Six unittest methods passed (three previous tag-49 tests and three
new tests). These cover all four column modes, nine alphabet/stride
combinations, empty checkpoint table, malformed padding and extent,
digest rejection, exact tag-49 reconstruction and ordinal parity.

The published blobs were verified identical to the locally tested:
- wide_entropy_research.py: 0f2d422f5f1a9c58f0302bd1f508c2d134688668
- compact_wide_index_research.py: 517fec079d575621195acbeaeba84d9ed5bfd253
- tests/test_compact_wide_index.py: 4c96f114198bab8a7acd2c9b4556f69bf78c605a

All 18 100000-note fixture/stride combinations passed exact
reconstruction, streaming SHA-256 and 202 ordinal queries each
(3636 queries). Sizes are complete indexed payload bytes, not archives.

| Keys | Distribution | Stride | Tag 49 | Tag 50 | Old index | New index |
|---:|---|---:|---:|---:|---:|---:|
|257|uniform|256|104032|102733|3120|1821|
|257|uniform|1024|101688|101377|776|465|
|257|uniform|4096|101104|101027|192|115|
|257|skewed|256|6264|5014|3120|1870|
|257|skewed|1024|3920|3621|776|477|
|257|skewed|4096|3336|3271|192|127|
|1024|uniform|256|131085|129932|3120|1967|
|1024|uniform|1024|128741|128406|776|441|
|1024|uniform|4096|128157|128086|192|121|
|1024|skewed|256|9884|8829|3120|2065|
|1024|skewed|1024|7540|7241|776|477|
|1024|skewed|4096|6956|6894|192|130|
|4096|uniform|256|164193|162894|3120|1821|
|4096|uniform|1024|161849|161526|776|453|
|4096|uniform|4096|161265|161194|192|121|
|4096|skewed|256|23798|22840|3120|2162|
|4096|skewed|1024|21454|21228|776|550|
|4096|skewed|4096|20870|20808|192|130|

The largest index reduction is 43.17% (776 to 441 bytes).
The largest complete payload relative reduction is 19.96%
(6264 to 5014 bytes). All synthetic fixtures, not a universal bound
or optimized Absolute comparison.

Reproduce:
    python -m unittest discover -s tests -p test_wide_entropy.py -v
    python -m unittest discover -s tests -p test_compact_wide_index.py -v
    PYTHONPATH=tests python compact_wide_index_benchmark.py --notes 100000

CI remains pending. No new native or GHXO registration; no production
codec changes and no engine modifications. Full verification remains
linear, and the standalone Python implementation copies compressed
components at opening. Native integration and full archive accounting
remain outstanding.
