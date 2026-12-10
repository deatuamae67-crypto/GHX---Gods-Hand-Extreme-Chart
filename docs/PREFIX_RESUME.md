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

## Native compression backend (v0.64 development)

    ghx-prefix-resume chart.json chart.stage chart.gxsi chart.ghx checkpoint-dir --profile absolute --adaptive-blocks --persist-pages --native-encoder ./ghx-native --workers 4 --max-notes 1000000000

The existing Python transaction manager, GXSI verification, physical prefix and compressed page-spool checkpoints remain in use. Each new indexed chunk is staged as exact <II>+JSON records in a temporary private directory and passed to the C++ `encode-prefix-chunk` helper. The helper validates every note and count/order, splits bounded input windows, runs 1..4 compression workers and verifies selected frames against exact source bytes before emitting ordinary physical blocks and relative offsets/bounds. Python relocates offsets into the persistent prefix and commits pages/state with the existing protocol. The helper outputs are not archives; discard both if any error occurs. Temporary files can remain after a forced kill. A new workspace binds the native executable SHA-256 and profile, but not worker count; switching workers is supported. Python and native encoder workspaces are intentionally not interchangeable. Native profile subset follows the existing CLI. The executable hash alone does not bind dynamically loaded libraries; keep the executable and runtime dependencies immutable. Final validation still checks the entire GHX independently against the stage. Native output may differ from Python in size and codec selection. No measured speedup yet. This is a hybrid backend, not a fully native checkpoint manager; temporary raw chunk disk I/O, process startup and Python page management remain. Tests compare output across workers, partial tail rollback, full recovery without native calls, independent digest, ordinary/grouped layouts and malformed raw input. CI pending.

## Persistent native binary session (v0.65 development)

Native backend now defaults to `--native-transport pipe`; `--native-transport files` retains the v0.64 per-chunk executable and file transport. One lazily launched `ghx-native serve-prefix-chunks` process receives all new nonempty chunks in an invocation. No raw/frame/row temporary files per chunk in pipe mode (one stderr spool per session). Protocol: server handshake GXPS version 1 (8 bytes), then client requests `<4sQQ>` magic GXPC, exact raw-record byte length and note count, followed by bytes. Request limit 8 MiB + 1 MiB + 13, derived from maximal GXSI target and last note event; metadata-only chunks need no request. Server receives complete bounded request before producing replies. Each frame message is `F` + `<II>` row and frame lengths + JSON row + exact physical frame, followed by `D` + `<QQQ>` count/blocks/frame bytes. EOF between requests ends the session. Invalid/truncated requests or encoder failure terminate the child; no successful terminal message is emitted. Python validates extents, offsets and terminal counts before committing a chunk. Failure leaves only uncommitted tails, rolled back by ordinary recovery. Child stderr goes to a temporary file to avoid pipe deadlock. Child is reaped on success or killed/reaped on exceptions. Protocol is local to trusted executable, not network-facing. Same executable and configuration can switch transport or workers; no new GHX wire revision. Compression worker tasks are still per-window, not a persistent thread pool. Initial request buffers are bounded, but codec scratch and whole-process RSS are not. Final full stage and archive validation remain. Benchmark script measures actual wall-clock split packing, resume, and fully completed replay for file/pipe transports, workers 1/4 on the same deterministic 16,000-note chart; exact archive and record hashes must match. No performance threshold or measured speedup yet; CI pending.

## Persistent worker pool (v0.66 development)

v0.65 all five workflows passed. In the 16,000-note benchmark (18 chunks, fast profile), total interrupted packing times in seconds for files/1, pipe/1, files/4, pipe/4 were Windows 1.361/1.107/1.337/1.070; Linux 1.295/1.211/1.220/1.161. Every archive was 514452 bytes with identical SHA-256. Fully completed replay took about 0.285–0.297 s Windows and 0.487–0.491 s Linux. Timings are single synthetic CI observations, not general performance guarantees.

PrefixChunkEncoder owns a persistent 2..4-thread pool for the native pipe session (one worker stays synchronous); each input chunk drains its own FIFO before returning. At most the configured number of outstanding windows; worker tasks share one immutable raw-window buffer with ordered verification instead of duplicating it. Frame verification uses string views and recomputed bounds without copying complete physical frames. Exceptions poison the session; destruction joins outstanding tasks. The file helper uses one pool per invocation. `serve-prefix-chunks --async-windows` retains an async-per-window control for benchmarking. New benchmark compares exact response bytes for 24 mixed-size requests at 1 worker and 4 workers (async versus pool), with malformed second request rejection. No protocol or GHX change. Native runtime/executable fingerprint binding still applies, so changing executable requires a fresh workspace. Python remains the checkpoint manager. No measured pool speedup yet; CI pending.

## Fused final verification (v0.67 development)

v0.66 native and reference workflows passed. Pool versus async at 4 workers: Windows 97.723 vs 114.025 ms; Linux 44.047 vs 51.282 ms, 24 requests / 17406 notes, identical response bytes. Separate native section scale workflow failed at apt dependency installation on ubuntu-latest, before build; pinned that workflow to ubuntu-24.04 for reproducible runner selection. CI pending.

Final prefix assembly now uses a deferred Stage event scan ONLY within the private transactional finalizer, fusing event SHA-256, full-stage fingerprint and exact record digest in one replay. Root/header/footer extents and root digest are verified at open; event integrity is verified at replay completion. No candidate can be published before successful replay and independent archive verification. The existing final fingerprint check of all inputs remains. Normal Stage construction and ordinary journal resume still verify events before callbacks. GXSI selected chunks up to 8 MiB use authenticated snapshots; oversized metadata chunks keep streaming two-pass reads. Full verification avoids one duplicate event scan. These changes reduce physical stage reads, not note validation or cryptographic coverage. Extra snapshot memory bounded at 8 MiB plus parser/encoder scratch; no RSS or wall-clock gain claimed. Tests compare streaming/snapshot identity, exact byte accounting, corruption before callbacks and deferred full-fingerprint replay. Native checkpoint management remains hybrid. No wire change.

## Native checkpoint transaction primitives (v0.68)

See [NATIVE_CHECKPOINT.md](NATIVE_CHECKPOINT.md). Native verify/recover/commit commands operate on existing Python schema-1/2 workspaces, with full committed stream hashes and exclusive lock. Incremental native writer and native GXSI reader remain open; the Python coordinator is still used for ordinary packing. CI pending.
