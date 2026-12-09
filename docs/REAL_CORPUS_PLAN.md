# Real chart corpus: inventory and equivalence gates (v0.45)

Read-only inspection of the engine repository, pinned to commit
[89fb122](https://github.com/deatuamae67-crypto/Gods-Hand-of-Principality-And-Demise/tree/89fb122df68cbc9f85d9cbc8e2d471934079420a).
No engine changes or conversion commands executed there.

The repository contains five candidate songs in
[modpacks/charts made in sniff](https://github.com/deatuamae67-crypto/Gods-Hand-of-Principality-And-Demise/tree/89fb122df68cbc9f85d9cbc8e2d471934079420a/modpacks/charts%20made%20in%20sniff).
The upstream README declares the following note totals; these declarations
are NOT independently counted by GHX. Git tree blob sizes are bytes.

| Song | Declared notes | GHB bytes | GHC bytes | GHN bytes |
|---|---:|---:|---:|---:|
| Amfoternost | 3,560,023,825,730 | 159318 | 243587 | 213012 |
| Overflow Redemption | 170,924,744,927,807 | 165987 | 228318 | 187870 |
| The System Failure Trap | 5,083,738,807,776,480 | 46525 | 45274 | 37124 |
| Andromeda Galaxy | 2^65536 - 1 | 1995 | 4691 | 12613 |
| Hopeless (Pixelified) | 2^65536 - 1 | 3182 | 5748 | 17076 |

Upstream distinguishes modern runs, older counted cells and translated
block repeats. GHX's explicit-record rule does not permit representing
a whole run as a note worth N or a procedural repeat instruction in its
record grammar. Do not equate an engine's compact stored cells or runs
with the number of GHX explicit records without independent expansion.
No comparison of compression ratios is made from the table alone.

The last two declared totals exceed GHX's uint64 count field. The first
three fit uint64 but would require enormous linear record processing.
Even a minimum GHX raw record (8 framing bytes plus a seven-byte JSON
note) requires at least 15 bytes before compression. For Amfoternost,
that is over 53 TB of logical record data, before any metadata; it is
not a lower bound on compressed physical size. This workload is not
feasible within the current CI storage and time budgets.

## Practical next benchmark

Use smaller actual JSON or THR charts with permission to process them.
Record source SHA-256, ordered explicit records and chart metadata.
Compare all completed GHX layouts including optional revision 8 groups:

    ghx-corpus-audit chart.json --profiles fast absolute --section-targets 128 --group-targets 16 64 256 --max-notes 10000000

For THR, select the exact part, and compare only verified equivalent
exports. The audit explicitly creates each requested base and grouped
candidate and validates every record. It materializes the metadata
skeleton for comparison, so is not a trillion-note import harness.
GHB/GHC/GHN importers are not implemented by this step; before adding
them, review upstream licenses and wire semantics, and enforce limits
before expansion. No record-list or engine integration is authorized
by these tests.
