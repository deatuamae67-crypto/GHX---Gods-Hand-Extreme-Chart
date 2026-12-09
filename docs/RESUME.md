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
