# Persistent indexed prefix resume (v0.62 development)

    ghx-prefix-resume chart.json chart.stage chart.gxsi chart.ghx checkpoint-dir --profile absolute --adaptive-blocks --max-notes 1000000000

Repeat the same command after interruption. The workspace holds
prefix.bin (ordinary GHX header and physical frames), rows.bin
(length-prefixed exact block offsets and temporal bounds), and state.json
(config, next GXSI chunk ordinal, committed note/block counts, committed
length and SHA-256 for both streams). A lock directory excludes cooperating
writers. After a hard kill, remove the lock only after ensuring the
previous process is no longer active. Use a private workspace.

Initial setup fully verifies the stage/index pair. Subsequent runs bind
source, stage and index SHA-256 and exact compression settings, verify
both committed stream prefixes, then truncate only uncommitted tails.
Each selected GXSI chunk is decoded to individual record bytes and
compressed in bounded input windows, with optional adaptive segmentation.
Both streams are flushed and fsynced before replacing state.json;
POSIX directory fsync is attempted. Checkpoint rollback does not attempt
to repair corrupted committed bytes. Atomic replacement and durability
depend on filesystem and storage guarantees. A crash before initial
state creation may require clearing an incomplete initial workspace.

Each GXSI chunk is an independent initial compression boundary:
windows do not cross chunks. The resulting valid GHX may differ in
size and bytes from ordinary pack. Same configuration, uninterrupted
versus resumed indexed packing should produce identical bytes. Empty
section-only chunks commit without producing notes. The pause threshold
--stop-after-chunks counts newly committed GXSI chunks.

Already committed chunks are not replayed through compression and
their index rows are retained. Finalization copies the physical prefix,
rebuilds directory pages from the saved row log, and scans GXST to
rebuild section metadata and compute the exact ordered record SHA-256.
The final GHX is independently validated including every record, root
and section metadata, and the inputs are re-fingerprinted before a
no-overwrite hard link publishes it. The workspace remains on success.
The final full stage scan and validation are intentional; no serialized
SHA-256 internal state, direct append to a published archive, or
unchecked skipped records. Trusted local checkpoints are not signatures.

This is Python-only for now, supporting ordinary paged 3/4/6/8 base 4/6,
fixed/adaptive encoding, with optional temporal index and grouped
directories. No native indexed prefix recovery, compressed page-spool
checkpointing, or hard RSS/durability guarantee. Tests cover resumed
output identity, uncommitted tail rollback, committed corruption,
settings mismatch, lock, empty charts and no recompression/replay of
completed chunks at finalization. CI pending.

## Persistent compressed pages (v0.63 development)

Add `--persist-pages` to create a schema-2 workspace. Schema-1 workspaces remain supported by omitting the flag; there is no automatic conversion. Schema 2 retains `block_pages.bin`, `block_entries.bin`, `section_pages.bin`, `section_entries.bin` and `section_log.bin`. The state binds committed lengths and SHA-256 for all five files, plus the start offsets of the incomplete block/section page in their row logs and completed section ordinal. Complete pages are appended as ordinary production PageSpool/SectionSpool output, never regenerated on resume. The incomplete page is reconstructed only from the bounded tail of its row log (fewer than the configured rows and at most one ordinary page). The new GXSI visit_chunk callback includes section-only chunks and validates their exact event hash and counts. All committed files are verified and uncommitted tails truncated; all five streams are fsynced before replacing state. Finalization copies stored pages and relocates directory entries with the existing writer; incomplete final pages may append uncommitted bytes, rolled back on retry. It rebuilds the root and grouped directory and independently scans the entire source stage for record and section-page digests, without recompressing completed section pages. Final archive must match schema-1 output byte for byte for identical settings. No hard RSS or speedup claim; extra disk files and fsyncs may cost more on small archives. Native port pending. New Windows/Linux regression tests cover equality, tail rollback, corruption, full replay without compression, empty charts. CI pending.
