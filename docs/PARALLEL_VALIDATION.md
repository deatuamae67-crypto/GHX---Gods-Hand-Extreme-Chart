# Bounded parallel native validation (v0.54 development)

Opt-in native validation and ordered record export:

    ghx-native validate chart.ghx --workers 4 --validation-buffer-mib 64 --max-notes 1000000000
    ghx-native records chart.ghx --workers 4 --validation-buffer-mib 64 --max-notes 1000000000

One Reader owns the archive stream, page and section caches, and
authenticated directories. Each worker receives an owned physical
frame and exact expected temporal bounds. It decodes the frame,
checks the SHA-256, walks every record to verify local framing, shape,
count and order, and verifies temporal bounds including revision 2.
The caller consumes completed results in original block order, checks
every record's section membership, global order and total count, and
invokes callbacks on the caller thread. There is no shared stream
seek, concurrent callback or per-worker copy of the root manifest.

The queue admits 1..4 asynchronous tasks. The 16..256 MiB configurable
buffer budget (default 64 MiB) charges compressed and decoded bytes;
worst-case 16 MiB space is reserved before reading the next frame.
This is not a hard process RSS bound: codec scratch, parser allocations,
metadata, temporal strings, allocator overhead and thread stacks are
additional. It does not alter wire-format block limits. The existing
sequential path remains the default; parallel mode does not reuse
the sequential decoded-window cache and may lose on identical blocks.
Small blocks may be dominated by thread startup costs.

Streaming callbacks are not transactional: a later error invalidates
the entire operation, even if an earlier prefix was emitted. CLI
validate emits success only after every task is consumed. The caller
must keep the archive immutable during validation as with the ordinary
Reader. All tasks own their input buffers; exceptions unwind the
pending futures before the Reader can be destroyed.

Native tests compare 1/2/4 workers against independent Python digests
and byte-for-byte sequential record exports for revisions 1–8, enforce
worker/buffer/note budgets, reject corrupted middle blocks, and test
empty archives. Runtime measurements are end-to-end and are not a
claim of speedup until observed. No GHX wire changes.
