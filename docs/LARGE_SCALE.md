# Large-file and integer-boundary audit (v0.42)

GHX uses uint64 for archive offsets and total note counts, uint32 for
section ordinals and raw record lengths, and bounded block/page payloads.
A uint64 field is not a promise of full uint64 filesystem support:
native std::streamoff is required to provide at least 63 value bits,
and filesystem/process limits may be lower. Python paged Sequence
lengths are restricted to sys.maxsize. Note budgets are uint64 values,
not a format-wide 10-million-note ceiling; set --max-notes explicitly.
A section ordinal has a real uint32 wire limit (up to 2^32 sections).
The 8 MiB block/page and 1 MiB record limits remain local resource and
wire constraints, not maximum file sizes. The default 64 MiB root
manifest policy is configurable via GHX_MAX_MANIFEST_BYTES. A 64 GiB
archive does not require a 64 GiB root.

The native writer spools directory data to temporary files, using explicit
large-file rewind APIs. Group width limits retained group entries to 256.
Paged readers retain bounded page and group caches. The section-paged
layouts avoid materializing all sections during streaming reads, but
explicit chart materialization, flat indexes, arbitrary root metadata,
codec scratch buffers, worker count and OS cache can still increase
memory consumption. No universal process RSS bound is claimed.

## Sparse seek regression (Linux)
    
    PYTHONPATH=. python tests/large_offset_conformance.py --native build/native/ghx-native

15 cases: revisions 1/2/3/4/8 at offsets above 2 GiB, 4 GiB and 64 GiB.
A sparse hole deliberately makes the first block extent invalid; the
second block is individually encoded and must be selectively readable.
Full validation MUST reject every sparse fixture. Physical allocation
is checked to be below 1 MiB per test. This is a positioning/overflow
test only, not a valid large archive or a measurement of compression.
Separate valid two-note files test note budgets around 2^32 and UINT64_MAX,
and reject budgets outside the wire integer range.

## Dense real file test (opt-in)

    python dense_scale.py --bytes 4294967296 --workdir /path/with/space --native build/native/ghx-native

For 64 GiB use --bytes 68719476736 and sufficient free storage. The
test writes actual stored blocks, eight individually encoded records per
block, validates every record and the ordered SHA-256, reads the final
block and optionally compares the native decoder's streaming digest.
The source is synthetic, intentionally uncompressed, and repeats
individual record bytes, never count multipliers or procedural note
commands. The test removes its temporary archive when finished.
CI runs only the 16 MiB dense smoke case; the >4 GiB and >64 GiB dense
runs require actual storage and are not claimed complete.

The separate million-note scale workflow measures realistic-sized
synthetic notes and compression. None of these tests alone establishes
multi-billion or trillion-note feasibility, real chart compression,
or a full security audit.
