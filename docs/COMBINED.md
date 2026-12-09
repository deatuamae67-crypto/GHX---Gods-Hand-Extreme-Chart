# Experimental revision 7 — combined section paging and trained models (v0.30)

Revision 7 combines the independently specified revision 5 model bank
and revision 6 section directory. No new note codec is introduced.
The file header is GHX1 followed by little-endian u32 7; footer magic
is GHP7. All physical ranges, section pages, block pages, digests and
compact block framing are exactly revision 6. The root is exactly the
revision 6 schema plus the revision 5 "models" key (five 256-entry
positive integer frequency tables summing to 4096 each). Block codec
27 is permitted, using the existing revision 5 grammar. No change to
revisions 1–6. See TRAINED.md and SECTION_PAGES.md for the component
grammars and bounds.

## Conversion and exact section preservation

    ghx-native pack chart.json base.ghx --profile absolute --section-rows 128 --indexed --workers 4
    python train_models.py base.ghx optimized.ghx
    ghx-native validate optimized.ghx

train_models.py now accepts revision 4 or 6. For 6, it creates a
revision 7 candidate and retains the original when the full candidate
is not strictly smaller (unless --force). All compressed section page
bytes and their individual SHA-256 values are copied unchanged.
Only the absolute offsets and directory hash are recalculated.
In particular, Python does not reserialize native-written JSON
section pages. Training does not access the full chart property.
It checks the independent note and section-page digests, the exact
small root chart, and source fingerprint before publication. Source
archives must remain immutable. Root model overhead is subject to
the existing metadata budget; each page and note block retains its
existing bounds.

Python and C++ readers support revision 7, with independent block and
section-page caches and existing temporal query semantics. Native direct training and writing from JSON are supported as of v0.31;
archive-to-archive training remains the Python tool.
Python restore to flat revisions 1/2 materializes all section
metadata and rewrites trained note blocks as stored or zlib. Reframe
rejects revision 7 so it cannot accidentally drop models or sections.

## Whole-file search (Python)

    python ghx_paged.py optimize chart.json best.ghx --profile absolute --page-targets 0 256 --block-sizes 262144 1048576 --section-targets 64 256 --train-models

The new --section-targets option adds revision 6 candidates for each
positive block-page target. --train-models implies comparing compact
revision 4 and its forced revision 5 candidate; it also adds revision
7 for each tested revision 6. The prior flat and revision 3 candidates
remain eligible. Every candidate is a complete validated file, and
the smallest is selected by actual bytes (ties use the stable tuple
size, block target, page width, adaptive flag, revision, section width).
Errors abort rather than silently dropping a failed candidate. For
large metadata beyond the flat budget, use direct section-paged pack
and train rather than the global search, which includes flat metadata
representations. Native global layout search has not been extended.
The search adds substantial compression work; it is finite, not an
absolute mathematical compression optimum.

## Tests

    python -m unittest discover -s tests -p test_combined.py -v
    python combined_benchmark.py --notes 20000 --sections 1000

The tests exercise forced codec 27 in revision 7, section byte
relocation, metadata budget, full-chart-access prohibition, corrupted
model and section directory, empty archive fallback, restore, and
exact smallest candidate selection. Native conformance checks both
indexed and unindexed archives, page/block/range access, and preserved
native JSON page spelling. The benchmark includes all archive bytes
and reports forced candidates even if larger. Synthetic results are
not proof of general superiority over THR. No engine integration or
external record-list review.

## Native direct training (v0.31)

    ghx-native pack chart.json best.ghx --profile absolute --section-rows 128 --train-models --workers 4
    ghx-native pack chart.json forced.ghx --profile fast --force-trained

The native packer first writes a validated revision 4 or 6 baseline,
trains five histograms on its bounded decoded blocks, then rereads the
immutable JSON to write a revision 5 or 7 candidate. It checks the source
SHA-256 before and after each pack and validates ordered records and section
pages. The smaller complete file wins; ties retain the baseline.
`--force-trained` retains the candidate for conformance even if larger.
A default block-page width of 256 is used when unspecified. Explicit
adaptive segmentation is supported; candidate boundaries can differ from
the baseline, and training uses the baseline boundaries. Global layout
search flags cannot be combined with training yet. Both temporary files
must fit on disk. Native archive-to-archive lossless block/page relocation
is not provided by this command. No new wire grammar is introduced.

## Native archive-to-archive training (v0.31.1)

    ghx-native train base.ghx optimized.ghx
    ghx-native train base.ghx forced.ghx --force --max-notes 10000000

Accepts revisions 4 and 6 only. Validates the complete source, trains on
bounded decoded blocks, and tests codec 27 without changing block boundaries.
Blocks for which the candidate is not smaller are copied in their original
physical representation. Section page payloads and raw sizes are copied
exactly; directory offsets and hashes are rebuilt. The exact root chart
JSON value is retained, including numeric and escape spelling. Full record
SHA-256, page bytes, root chart and layout are checked before publication.
The input fingerprint is checked and fallback is an independent byte copy,
not a hard link to the source. No JSON chart export or external interpreter
is required. Source files must remain immutable. Existing outputs are refused.

## Native global layout search (v0.32)

    ghx-native pack chart.json best.ghx --profile absolute --indexed --workers 4 --optimize-blocks 262144 1048576 --optimize-layouts --optimize-headers --optimize-segments --section-targets 64 256 --train-models

The native optimizer compares complete validated archives: flat revision
1/2, paged revision 3, compact revision 4, forced archive-trained revision 5,
section-paged revision 6 for each section target, and forced archive-trained
revision 7. Training implicitly includes compact candidates. `--optimize-layouts`
uses page targets 0, 64, 256, 1024. `--section-targets` defaults to no extra
section layouts, and defaults the block-page width to 256 if no page layout
is specified. `--section-rows` instead fixes a section-paged layout, and can
be combined with block/segment search and training, but not a flat-layout
search. Use this fixed layout if a flat chart skeleton exceeds metadata budget.

Each trained candidate is derived from its baseline with native `train`,
keeping the baseline block boundaries (no resegmentation after training).
The single-layout `--train-models` path retains its existing direct JSON
training policy. These are finite policies, not exhaustive mathematical
compression optima. Candidates are evaluated one at a time; the best file
and the current baseline/trained pair occupy temporary disk space. Ties use
(size, block target, page width, adaptive flag, revision, section width).
The result reports `section_rows` and `candidates`, including forced trained
candidates that lose. Errors abort the search; no candidate is silently dropped.
