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
