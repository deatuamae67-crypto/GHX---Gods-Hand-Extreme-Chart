# Native checkpoint transactions (v0.68 development)

    ghx-native checkpoint-verify checkpoint-dir
    ghx-native checkpoint-recover checkpoint-dir
    ghx-native checkpoint-commit checkpoint-dir

Native C++ administrative transaction primitives for existing Python
prefix workspace schemas 1 and 2. They acquire the same exclusive
lock directory, require private regular non-hardlinked files, validate
bounded JSON state, descriptors, layout/counters, GHX header and SHA-256
of every committed stream. Verify reports uncommitted tail bytes without
modifying data; recover first verifies ALL streams, then truncates only
uncommitted tails and syncs modified files. A failed truncation can leave
some tails removed but never intentionally removes committed bytes.
The lock is removed on ordinary exception/exit; stale locks require an
operator check after forced termination.

Commit requires a caller-created state.next.json in the same workspace,
with identical configuration, strictly increased chunk ordinal,
nondecreasing counters/lengths and hashes matching exact stream extents.
The old prefixes and proposed new prefixes are both hashed; all streams
and candidate state are synced before atomic replacement (POSIX rename
and directory fsync, Windows MoveFileExW replace/write-through).
Do not invoke commit while another writer is running. It is an
administrative primitive, not a way to create or authorize source
records; the caller must produce the candidate state using validated
compression and event boundaries. No new state initialization or
automatic conversion. Hashes are not signatures; this tool does not
verify the source/index binding against external files or interpret
all compressed frames. Final archive validation remains mandatory.

This establishes native transaction/recovery operations without changing
existing Python state grammar. The current Python encoder remains the
incremental writer and checkpoint coordinator; the C++ command is not
called on every chunk, since full prefix hashing per commit would have
quadratic I/O cost. Native indexed GXSI traversal and incremental
checkpoint hashing/assembly are still to be implemented. Tests create
real schema-1/2 Python workspaces, verify tails, prove no truncation on
committed corruption, publish a valid prepared state and finish with
Python independent archive validation. CI pending. No GHX wire change.

## Incremental native advancement (v0.70 development)

Create a native-backed schema-1 workspace using the same executable and ordinary `ghx-prefix-resume --native-encoder PATH --stop-after-chunks 1` (omit --persist-pages). Then:

    /absolute/path/ghx-native checkpoint-advance chart.json chart.stage chart.gxsi checkpoint-dir --workers 4

Optional `--stop-after-chunks N` pauses after N newly committed chunks. The command locks the workspace, checks configuration and full source/stage/index/executable fingerprints, validates GXSI, checks the committed ordinal, and hashes both committed physical streams once before truncating tails. It uses StageIndex and PrefixChunkEncoder directly in one process, writing ordinary physical frames and relocated length-prefixed row records. Two live SHA-256 contexts are seeded by the initial verification and updated only on append; cloning the contexts for digest snapshots avoids re-reading earlier bytes. Each chunk syncs both streams and atomically replaces ordinary state.json. Initial and appended hashed bytes are reported separately (excluding input fingerprint scans). Input fingerprints are checked again before returning; immutable private files are required. No serialized SHA internal state. If interrupted after a data write, the old state remains the recovery boundary; a stale `state.native-next.json` or lock after a hard kill requires manual inspection/removal after confirming no writer is active. The executable must be invoked by an accessible path matching the stored fingerprint (prefer absolute path). Schema 2 compressed page checkpoints are not yet supported by advance. Final archive assembly and independent GHX validation remain via the existing Python command, with the same configuration. It can finalize a completed workspace without any native compression calls. CI tests verify native/Python byte identity, hash accounting, corruption rejection, worker changes and tail rollback. This is native indexed compression plus incremental prefix transaction management, not fully native archive initialization/finalization. No GHX wire change; CI pending.

## Autonomous schema-1 lifecycle (v0.71 development)

Once source-bound GXST and GXSI exist, the checkpoint packing lifecycle can run without Python:

    /absolute/path/ghx-native checkpoint-init chart.json chart.stage chart.gxsi checkpoint-dir --profile absolute --adaptive-blocks --section-rows 128 --group-width 64 --max-notes 1000000000
    /absolute/path/ghx-native checkpoint-advance chart.json chart.stage chart.gxsi checkpoint-dir --workers 4
    /absolute/path/ghx-native checkpoint-finalize chart.json chart.stage chart.gxsi checkpoint-dir chart.ghx

Init requires a new private workspace, verifies the source/index and writes a Python-compatible schema-1 state and empty streams. A failure during initialization may leave an incomplete workspace; inspect/remove it before retry. Finalize requires every chunk committed, verifies all hashes, copies the exact physical prefix and rebuilds ordinary page spools from saved row offsets/bounds using native Writer. Replays StageIndex for exact ordered record SHA-256 and section metadata, lexically inserts section skeletons into the root preserving numeric spelling, independently opens and validates the whole candidate with Reader, checks root/layout and section digest, syncs and publishes via a no-overwrite hard link. No note recompression. Original workspace is unchanged. Native directory/manifest encoding may differ from Python; physical prefix and record stream must match. Existing schema-1 Python/native-backed workspaces remain compatible. Full verification and final prefix copy still cost I/O; no performance measurement yet. GXST/GXSI creation remains Python, schema-2 native page persistence not implemented. Tests cover rev3/4/6/8, indexed/nonindexed, adaptive/fixed, empty chart, refusal of incomplete/corrupt state and cross-language finalization. CI pending. No GHX wire change.

## Source-to-archive native path (v0.72)

Precede the schema-1 lifecycle commands with `ghx-native stage-build chart.json chart.stage chart.gxsi`. The full source-to-GHX checkpoint path is implemented without Python. Stage and index creation is not itself resumable; native schema-2 persisted page spools remain pending. See [STAGE_INDEX.md](STAGE_INDEX.md) for lexical interoperability and pair-publication limitations. CI pending.

## Native persisted page spools (v0.73 development)

Add `--persist-pages` to checkpoint-init for schema 2; advance/finalize infer the schema from state.json. Existing schema 1 remains supported. All seven streams have live incremental SHA-256 contexts; all committed prefixes are authenticated before any truncation. Completed block pages reuse the production native page encoder and completed section pages use the same raw/zlib envelope and directory layout. Pending rows are restored only from the bounded log tail; new rows and section skeletons (including empty sections) are appended and completed pages persisted before state publication. Finalization copies the stored full page prefixes into ordinary Writer spools and restores only the incomplete block page from rows.bin; complete section pages are copied and the last section page is rebuilt from the fully verified stage replay. Root, section and record digests plus independent archive validation remain mandatory. No claim of identical compressed page choices across languages; Python-compatible workspace fields and on-wire pages. Native tests exercise both layouts, tail rollback, physical reuse, cross-language completion and corruption rejection. CI pending. Stage creation remains non-resumable; directory relocation and independent full validation remain required. No GHX wire change.
