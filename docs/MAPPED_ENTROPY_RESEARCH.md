# v0.98 — bounded native mapped entropy payloads

The experimental IndexedEntropyView now has a file-backed overload:
tag, path, uint64 byte offset, bounded stored length, expected raw
length. Existing owned-string construction remains available.
MappedPayload is RAII-owned, read-only, with POSIX mmap/MAP_PRIVATE
and Windows CreateFileMappingW/MapViewOfFile. The offset is aligned
down to the operating system mapping granularity; the exposed view
is restricted to the requested bytes. The view and its dictionary
references remain valid only during the reader lifetime.

The constructor checks regular/disk file extent, offset and length
without overflow, bounds the payload by 8 MiB, and checks host offset
representability. No complete file or expanded block is copied into
an application-owned buffer. The operating system still performs
page faults, disk reads and page caching. The mapping is not a
guarantee of constant I/O latency or zero physical memory use.
Input must remain immutable for the view lifetime: on POSIX,
external file truncation can invalidate the mapping. Windows opens
with read sharing only. This is not a concurrent-writer protocol.

The existing full verification streams SHA-256 and checks all
checkpoints before selective access; it remains linear in record
count and bytes. The global archive lookup remains Python-only.
No production codec registration, GHXO native integration, or
change to note grammar.

Cross-language tests compare the owned and mapped readers, both
tags, unaligned offsets near 4 KiB and 64 KiB, invalid ranges,
truncated/extended payloads and 64-bit overflow attempts. Linux
also exercises a sparse file with the payload beyond 4 GiB; Windows
uses small files to avoid large allocation. The >4 GiB Windows
case is not tested yet. Linux and Windows CI queued at publication;
no measured speedup or compatibility certification yet.
Previous codec-40 promotion and GHXO gates remained pending at
inspection. No engine changes.
