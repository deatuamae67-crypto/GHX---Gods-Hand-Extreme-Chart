# Seekable multi-block byte compression (v0.47)

GXS0 is a research-only outer envelope, not revision 9. It compresses
arbitrary consecutive bytes of a complete ordinary GHX archive, including
multiple physical blocks, checksums and metadata. No note grammar changes.

Header: <4sIQ> (GXS0, logical chunk width, source bytes).
Each chunk contains a generic stored/DEFLATE/bzip2/Zstandard/raw-LZMA2
payload. The trailing directory contains one <QBII32s> entry per chunk:
physical offset, codec, raw bytes, stored bytes, SHA-256 of raw chunk.
Footer <4sQQ32s32s> (GXSE, directory offset, chunk count, SHA-256 of
directory, SHA-256 of complete original). Cost is 16 + 49*N + 84 bytes
plus payloads. Compare with GXR0's lower sequential overhead. All original
GHX integrity fields remain byte-identical.

A bounded file-like reader verifies the whole fixed directory on open,
retains a single decompressed chunk, and serves the existing Python GHX
readers without reconstructing an intermediate file. Full verification
checks every chunk and the original SHA-256; a selective read verifies
only the accessed chunks and the inner reader's relevant integrity
checks. A hash is not a signature. The reader does not claim the whole
archive is verified until full validation. It does not accept GHXH
as a nested chart in the research adapter.

The benchmark compares real focused GHX files at 64 KiB, 1 MiB and 8 MiB
raw block targets, GXR0 and GXS0 at 64 KiB and 1 MiB logical chunk widths.
Every candidate is reconstructed and independently checked against the
ordered explicit-note digest. First/middle/last block queries are compared
with the ordinary reader; decoded chunk bytes include directory opening.
No direct native reader or production format adoption yet.

## Measured v0.47 result

CI 48389704142 passed Windows and Linux with identical size results. At 100,000 notes, the best focused GHX sizes with 8 MiB block targets were 634/769/770/220,525 bytes for identical/stacks/periodic/irregular. GXR0 best sizes 557/849/853/220,626; GXS0 605/897/901/220,674. Only the identical case established an outer-envelope gain relative to focused GHX. These are not comparisons against full Absolute at this scale. Neither envelope is promoted.
