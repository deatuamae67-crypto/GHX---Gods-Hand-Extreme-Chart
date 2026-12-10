# Resumable compression (v0.55 development)

Python command:

    python ghx_resume.py chart.json chart.ghx chart.journal --profile absolute --block-size 8388608 --max-notes 1000000000

Repeat exactly the same command after interruption. The journal binds the
full source SHA-256 and exact compression/layout settings. It contains a
configuration header and one committed frame per fixed input window,
with raw/stored lengths, note count, codec, raw SHA-256 and compressed
SHA-256. Frame appends are flushed and fsynced. The journal is not a GHX
archive, and its hashes are not signatures.

Recovery replays the original JSON from byte zero, verifies every
checkpoint frame against exact freshly serialized records, and rebuilds
the directory/section metadata. Complete recovered frames are decoded
and checked but not recompressed. A partially written terminal frame
is truncated; a complete frame with a bad checksum or mismatched
source/configuration is rejected. An exclusive lock file prevents
cooperating simultaneous writers. After a hard kill, a stale .lock
may remain; remove it only after confirming the prior process has
stopped. Use a private, trusted checkpoint directory.

The final candidate is independently validated against the source
record digest and root/section metadata, source SHA-256 is checked
again, then an exclusive hard link publishes the complete archive.
The journal is retained on success and may be removed manually.
The destination must not exist. Stop-after-blocks is an explicit
test/pause control; a paused report never claims a valid archive.

Supports fixed-window revision 3/4/6 and grouped revision 8 with
base 4/6. Does not yet resume adaptive segmentation, trained banks,
native compression, global optimization or GHXH creation. Replaying
the JSON, decoding recovered blocks, writing the candidate, and
independent validation still cost time; only compression is reused.
Disk overhead is approximately the compressed frames plus the candidate
and temporary index spools. Per-block fsync can be costly. The protocol
does not certify crash durability on every filesystem or storage device.
No wire-format change, record aliases or repeat counts.

## Native fixed-window resume (v0.56 development)

    ghx-native pack chart.json chart.ghx --profile absolute --block-size 8388608 --page-rows 256 --compact-blocks --checkpoint chart.native-journal --max-notes 1000000000

The native journal uses distinct GXNJ magic, version 1, source SHA-256, nine little-endian u64 settings (profile enumeration, block target, page rows, indexed, compact, compressed manifest, section rows, group width, note budget), then SHA-256 of that header. Frames use the same 77-byte framing as the Python journal (codec, u32 count/raw/stored, raw and packed SHA-256, payload). Native and Python journal files are deliberately not interchangeable. The native writer uses an internal fixed-window compression callback, checks exact recovered bytes against the replayed lexical source, fsyncs/commits each frame and calls the existing transactional pack verifier. It checks the source fingerprint and journal exhaustion before publication. A directory named JOURNAL.lock prevents cooperating concurrent native writers. Remove a stale lock only after confirming process termination. The checkpoint directory must be private and trusted.

Native CLI supports ordinary fixed layouts 1/2/3/4/6; grouped layout is available through the WriterOptions API, not this CLI. No adaptive segmentation, trained models, parallel workers or global search in resume mode. Cache is disabled in this path so every original window has a journal frame. --stop-after-blocks N pauses after N new durable frames; no archive is published. The source must still be replayed and revalidated; no reduced JSON reread cost is claimed. Native tests compare complete output against uninterrupted pack, check full journal replay, truncated/corrupt tail, altered source, stale lock and budgets. Python v0.55 path identity bug corrected: compare canonical paths and only use samefile when both exist. CI pending.

## Adaptive and parallel native recovery (v0.57 development)

Native journal version 2 (GXNJ version byte 2) is selected by --adaptive-blocks or --workers 2..4. Version 1 remains unchanged for fixed single-worker operation. V2 adds an adaptive-policy u64 to the original configuration before its hash. Worker count is not bound because it does not change window selection; fixed V2 still requires at least two workers to select V2, while adaptive V2 can use 1..4. A window is committed as a 48-byte header (u64 rows, u32 raw length, u32 selected frame count, SHA-256 of raw window), then 1..4 entries (u32 physical frame length, SHA-256 of frame, exact physical frame). Each selected physical frame is verified against the exact contiguous source slice and record boundaries; temporal bounds are recomputed. The entire window is fsynced before publication. Partial terminal windows are discarded in full; complete corrupt frames fail closed. Only the caller thread touches the journal. Up to four compression tasks run concurrently and commit in input order. In V2 reused_blocks/new_blocks and --stop-after-blocks count initial windows, not selected physical frames. Completed but not committed tasks may be lost at interruption. Memory includes up to four raw-window copies and encoder scratch; no hard RSS claim. Python adaptive resume and faster source replay are still pending. No new GHX wire revision or codec.

## Python adaptive recovery (v0.58 development)

`ghx-resume ... --adaptive-blocks` selects GXRJ v2, with schema 2 and adaptive=true in its hashed configuration. GXRJ v1 fixed-window journals remain unchanged. V2 stores a 48-byte window header (u64 row count, u32 raw length, u32 frame count, raw SHA-256), then 1..4 ordinary journal frames (77-byte header and compressed bytes). Each frame must decode byte-for-byte to the corresponding source slice and end at a record boundary. The combined partition must cover the whole input window. The writer commits the entire selected partition with one fsync. Incomplete terminal windows roll back to the beginning of that window. Existing complete corrupted frames are rejected. Temporal bounds are recalculated per selected part; all physical blocks are written as ordinary GHX. Counters and pause thresholds refer to original windows. Tests cover fixed-v1 compatibility, adaptive output identity, grouped/section layouts, multi-frame partitions, truncation, corruption and no recompression. CI pending.

### Source parser checkpoint design constraints

The existing JSONStream parser is recursive and accepts arbitrary member order. A byte offset alone cannot restore the nesting stack, already-seen keys, exact lexical values, partially assembled metadata, section ordinal or SHA-256 state. Text-mode tell cookies also are not portable raw byte offsets. A future random-position replay must either persist a fully specified parser state plus metadata spools, or build a complete source-bound, independently validated explicit-record staging stream. This stage does not claim either feature. Source fingerprinting, full JSON replay and independent final validation remain mandatory; no source records are skipped.

## Source-bound explicit-record staging (v0.59)

See [STAGING.md](STAGING.md). An optional GXST staging stream avoids re-entering the original structural JSON parser on resume. The original source SHA-256 and full stage event integrity remain checked, and the final candidate is independently validated. No random-position restart or native stage support yet.
