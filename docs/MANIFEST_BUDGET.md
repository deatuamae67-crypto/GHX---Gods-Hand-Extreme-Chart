# Manifest resource budgets (v0.17)

No format change or additional note codec. The plain GHXE footer length
is an unsigned 64-bit wire value. The compressed GHXZ payload begins
with a 32-bit little-endian expanded length followed by one complete
zlib stream. Writers choose GHXE when the expanded length cannot fit
GHXZ or compression does not reduce bytes. All old file offsets,
record hashes and note semantics are unchanged. Readers predating
v0.17 retain their own implementation limit.

GHX_MAX_MANIFEST_BYTES is a positive decimal byte count. Unset means
67,108,864 (64 MiB). No value of zero or negative number means unlimited.
The setting is honored by Python chart metadata parsing, pack, optimize,
index, unpack, inspect, verify, metadata repack, editor, THR metadata
import/export and the independent validator, as well as native pack,
optimization, validation and temporal reading. Both stored manifest
size and its declared expanded size are checked before reading or
decompressing. Python and native process-addressable size checks remain.
THR-specific entry, dictionary and frame constraints still apply.

Native JSON parsing has a separate node budget. GHX_MAX_MANIFEST_NODES
may override it; default is 4,000,000 at or below 64 MiB, otherwise
max(4,000,000, floor(byte_budget/16)). This setting affects manifest
parsing only; note JSON parsing retains its own limits. Depth limits and
RapidJSON's implementation limits remain. Python and C++ may accept
different exceptional JSON input; byte budgets alone do not guarantee
equal memory use.

Choose budgets for trusted input and sufficient RAM. The decoded JSON
tree, copies of metadata, directories, temporal indexes, parallel
reader state and compression scratch may consume multiple times the
specified bytes. The budget is not an RSS ceiling. Neither implementation
has a constant-memory manifest reader yet. Larger files can still fail
due to allocation failure, parser limitations, address space or
filesystem limits. Keep the environment stable while an operation runs.

Existing block/record limits (8 MiB/1 MiB), note validation budgets and
wire field ranges remain. None of these allows multiple notes to count
as one record. This version does not claim TB/PB scale.

The dedicated Linux regression creates real 65 MiB metadata in a chart
with two explicit duplicate notes, then tests both plain and compressed
outputs produced by both writers. The default budget must reject them;
a 96 MiB budget must admit them, with independent validation and exact
note bytes. This is a metadata-size boundary test, not a large-note-count
benchmark. See tests/large_manifest_conformance.py.
