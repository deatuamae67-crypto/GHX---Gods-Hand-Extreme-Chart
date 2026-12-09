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
