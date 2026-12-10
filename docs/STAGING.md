# Explicit-record staging (v0.59 development)

    python ghx_stage.py chart.json chart.stage --max-notes 1000000000
    python ghx_resume.py chart.json chart.ghx chart.journal --stage chart.stage --profile absolute --adaptive-blocks --max-notes 1000000000

GXST v1 is a local staging cache, not a GHX archive. Header: 8-byte
magic/version and 32-byte original JSON SHA-256. Events use little-endian
u8 kind, u32 section ordinal, u64 payload length. Kind 0 is one explicit
canonical note JSON payload; kind 1 is the completed section skeleton.
No note aliases, generators or counts-as-notes. Event order preserves
source section and note order. The root chart skeleton follows the
events, with an empty song.notes array. Footer <4sQQQQ32s32s> contains
GXSE, root offset/length, note count, section count, SHA-256 of all
event bytes and SHA-256 of root bytes. Counts are verified by scanning.

Stage build uses the established streaming JSON parser, verifies the
roundtrip event stream and record digest, rechecks the original source
fingerprint and publishes with a no-overwrite hard link. The stage must
be created from the original source in a trusted local directory; hashes
detect accidental corruption, not a maliciously forged source binding.
There is no signature or proof of provenance. Before resume modifies
its journal, it checks stage binding, root and full event hash. Replay
checks event boundaries, ordinals, counts, section metadata and digest.
Final ordinary GHX is independently validated. Journal compatibility
is retained because each staged note is the exact canonical byte string
the original Python parser would serialize. Indexed packing still parses
each note for bounds. Nonindexed packing can consume note bytes directly.

The original JSON is still read for SHA-256, the stage is scanned from
its beginning, recovered compressed blocks are checked, and metadata
and output are rebuilt. This avoids repeated structural JSON parsing
and serialization; it is not direct random-position resumption.
Staging can require substantially more disk space than GHX. Creation is
not itself resumable. No native stage reader yet. Use a private, immutable
stage and source during operations. New regression tests cover stage
replay without the JSON parser, normal/staged journal interoperability,
grouped section layouts, corrupt stage rejection and empty charts.
No GHX wire change. CI pending.

## Native staged recovery (v0.60 development)

    ghx-native pack chart.json chart.ghx --profile absolute --page-rows 256 --compact-blocks --adaptive-blocks --workers 4 --checkpoint chart.native-journal --stage chart.stage --max-notes 1000000000

The native reader consumes Python GXST v1 directly. It validates source binding, root and event hashes before checkpoint writes, then validates event extents, ordinals and counts during replay. The existing native Writer validates each note and the final Reader validates membership, metadata and record digest. Root JSON is parsed separately with the section events inserted into its empty notes array. Section-page metadata is streamed when configured. GXNJ v3 uses the v2 window grammar and additionally binds the full stage SHA-256 in the header; stage and source fingerprints are rechecked before publication or pause. Staged native checkpoints never mix with v1/v2 lexical-source journals. Worker count 1..4 may change. Python canonical note bytes can differ from the native parser's original lexical spelling (e.g. escaped strings); staged mode intentionally reproduces the Python stage, not necessarily native lexical bytes. Stage remains a trusted local cache, not a signed proof of provenance. Still scans the stage from its start; no random-access resume yet. Tests compare staged native replay, ordinary record digests, Python interoperability, worker changes and corruption rejection. CI pending.

## Persistent ordinal index (v0.61)

See [STAGE_INDEX.md](STAGE_INDEX.md) for GXSI v1, a separate verified event-boundary index with direct ordinal record range access. Whole compression restart at an indexed position is not yet implemented.
