# GXSI v1 ordinal index (v0.61 development)

    ghx-stage-index build chart.json chart.stage chart.gxsi --max-notes 1000000000
    ghx-stage-index verify chart.json chart.stage chart.gxsi --max-notes 1000000000
    ghx-stage-index records chart.json chart.stage chart.gxsi 1000 2000 --trusted-index > records.bin

Ranges are half-open original note ordinals, not timestamps. Each
exported record is the ordinary GHX <II> section/length followed by
exact canonical note bytes. Index creation and full verification
scan the complete stage, validate all events and exact chunk boundaries,
check the original source fingerprint and full stage SHA-256, and
publish without overwrite. Source and stage must be immutable during use.

Header <8sQ40s100s32sQ>: GXSI version 1, stage size, exact stage
header/footer, SHA-256 of stage, byte target (64 KiB, 1 MiB, 8 MiB).
Entries <QQQQQQBB32s>: byte start/end, note start/end, section start/end,
pending-note flags at both boundaries, SHA-256 of exact event bytes.
Each chunk ends at the first complete event at or after the target, or
end of events. An individual large metadata event may exceed the target;
this is not a hard chunk memory bound. Footer <4sQ32s>: GXIE, entry
count and SHA-256 of header plus all entries. Entries are contiguous;
empty sections may produce zero-note chunks. Binary search finds the
first chunk whose exclusive note end exceeds the requested ordinal.

Index open validates the complete table and stage header/footer/root,
without reading all stage events. By default records performs full
verification before selection. Explicit --trusted-index skips full
source/stage scans; requires an immutable previously verified pair,
does not read the source path, and checks each selected chunk hash
before emitting records, then checks event syntax, ordinal, counts
and hash again. The table still requires a sequential scan; lookup is
logarithmic after open. Hashes are not signatures. Output is streaming:
discard all output if an error is reported. Use binary-safe shell
redirection. Record range limits are distinct from the total note budget
in full verification. Statistics count selected event bytes read twice,
excluding index/root reads and optional full verification.

This supplies direct access to record ranges and verified event boundaries,
not arbitrary-position compression restart. Reconstructing the existing
candidate prefix, section spool, adaptive window state and global ordered
digest still requires further work. No changes to GXST or GHX wire formats.
CI pending.

## Persistent prefix use (v0.62)

See [PREFIX_RESUME.md](PREFIX_RESUME.md). Corrected malformed JSON in the original index fixture (missing closing notes-array bracket); v0.61 index tests failed before indexing on both platforms. Rerun pending. The new Python path retains physical frame prefixes and exact row logs and resumes at committed GXSI chunk boundaries. It still rebuilds compressed directory pages and performs full final stage validation.

## Bounded authenticated snapshots (v0.67)

Selected chunks up to 8 MiB are read once into a bounded byte snapshot, SHA-256 verified before callbacks, then parsed from those exact bytes. Larger chunks (possible for metadata) retain streaming two-pass verification. `event_bytes_read` now counts actual selected stage bytes (one or two passes as appropriate). Full index verification no longer repeats the separate Stage constructor event scan: the canonical entries scan verifies event grammar, counts, boundaries and whole event SHA-256, with full stage and source fingerprints still checked before and after. No index wire change. CI pending.

## Native GXSI reader (v0.69 development)

    ghx-native stage-index-verify chart.json chart.stage chart.gxsi --max-notes 1000000000
    ghx-native stage-index-records chart.json chart.stage chart.gxsi 1000 2000 --trusted-index > records.bin

C++ StageIndex opens Python GXST/GXSI v1 directly, validates exact header/footer binding, root JSON, table extent/hash, contiguous ordinal chain and flags. Binary-search locate uses 64-bit ordinals, skips empty-section-only chunks, and holds no complete index table in memory. Chunk visit validates hashes before callbacks, uses an 8 MiB snapshot or larger streaming two-pass fallback, checks event boundaries, counts, pending-note flags, canonical byte-target cuts and note/section shape. Full verify checks whole event SHA-256, full source/stage fingerprints before and after, and index stability. Native validates JSON shape and lexical byte integrity; unlike the Python verifier it does not reserialize every value to establish Python canonical JSON spelling. Exact payload bytes are preserved. Trusted range mode requires an immutable previously verified pair; no source read; hashes are not signatures. Binary output is ordinary explicit <II>+JSON records, statistics on stderr; discard output on any failure. No GXST/GXSI/GHX wire change. Tests compare Python/C++ range bytes and read counts, empty sections/chart, bad source binding, corruption and budget rejection. CI pending. Native index building, incremental checkpoint transaction hashing and autonomous native archive assembly are not implemented in this stage.

## Native paired stage construction (v0.72 development)

    ghx-native stage-build chart.json chart.stage chart.gxsi --target-bytes 1048576 --max-notes 1000000000

The native lexical streaming parser emits each note and section skeleton individually, building GXST and GXSI chunk entries during the same source parse. The index table is spooled to disk; no complete chart or table is materialized. Exact source fingerprint, stage/root/event/chunk/table hashes, counts and roundtrip note/section digests are checked before publication. Target options 64 KiB, 1 MiB, 8 MiB. Both outputs must be fresh. File data are synced and published by no-overwrite hard links; pair publication is not atomic across two filenames and a hard kill can leave one output. Ordinary second-link failure attempts rollback of first link. Private immutable inputs and outputs required. Native preserves lexical number/escape spelling, whereas Python GXST checks its own canonical JSON; native stages with different spellings are valid for the native pipeline but may not pass Python's canonical stage verifier. The wire grammar is unchanged. Tests cover exact Python pair identity for canonical input, native lexical differences, all-native checkpoint lifecycle, malformed source, budgets, empty chart. CI pending.

## Resumable native staging (v0.74 development)

    ghx-native stage-build chart.json chart.stage chart.gxsi --checkpoint stage-work --target-bytes 1048576 --max-notes 1000000000

Repeat the same command after interruption. Optional `--stop-after-chunks N` pauses after N newly committed complete GXSI chunks. The private workspace contains events.bin (GXST header plus event prefix) and a 169-byte GXSJ v1 state: 8-byte magic, source SHA-256, eight LE u64 fields (target, budget, committed byte length, note count, section count, source section start, source end cursor, chunk count), pending-note flag, prefix SHA-256, state SHA-256. Before publishing each state, sync the event prefix; replace state atomically and sync directory on POSIX. On resume, authenticate state and source fingerprint, authenticate committed event prefix before any tail truncation, reconstruct digests and table from committed events without reparsing prior source notes, and seek to the recorded section boundary or last note end inside the current sectionNotes array. Root metadata and current section metadata before sectionNotes are reparsed. The source must be immutable; hashes are not signatures. No serialized SHA state. Final partial chunk is not committed separately and may be rebuilt. Final stage is an independent copy (never a hard link to mutable workspace); full candidate and exact ordered record/section validation still required. Pair publication not atomic, staging workspace retained. A forced kill may leave a stale lock or state.next.bin; inspect/remove only after ensuring the writer is inactive. Initialization failure may require clearing incomplete workspace. No hard power-loss guarantee. Extra disk space and full prefix/source fingerprint reads remain; no measured throughput gain yet. Tests compare uninterrupted versus resumed exact stage/index bytes across section and note boundaries, corrupt committed data, uncommitted tails, source change and replay. CI pending.
