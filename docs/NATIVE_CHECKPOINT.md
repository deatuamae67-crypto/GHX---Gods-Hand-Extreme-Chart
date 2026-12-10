# Native checkpoint transactions (v0.68 development)

    ghx-native checkpoint-verify checkpoint-dir
    ghx-native checkpoint-recover checkpoint-dir
    ghx-native checkpoint-commit checkpoint-dir

Native C++ administrative transaction primitives for existing Python
prefix workspace schemas 1 and 2. They acquire the same exclusive
lock directory, require private regular non-hardlinked files, validate
bounded JSON state, descriptors, layout/counters, GHX header and SHA-256
of every committed stream. Verify reports uncommitted tail bytes without
modifying data; recover first verifies ALL streams, then truncates only
uncommitted tails and syncs modified files. A failed truncation can leave
some tails removed but never intentionally removes committed bytes.
The lock is removed on ordinary exception/exit; stale locks require an
operator check after forced termination.

Commit requires a caller-created state.next.json in the same workspace,
with identical configuration, strictly increased chunk ordinal,
nondecreasing counters/lengths and hashes matching exact stream extents.
The old prefixes and proposed new prefixes are both hashed; all streams
and candidate state are synced before atomic replacement (POSIX rename
and directory fsync, Windows MoveFileExW replace/write-through).
Do not invoke commit while another writer is running. It is an
administrative primitive, not a way to create or authorize source
records; the caller must produce the candidate state using validated
compression and event boundaries. No new state initialization or
automatic conversion. Hashes are not signatures; this tool does not
verify the source/index binding against external files or interpret
all compressed frames. Final archive validation remains mandatory.

This establishes native transaction/recovery operations without changing
existing Python state grammar. The current Python encoder remains the
incremental writer and checkpoint coordinator; the C++ command is not
called on every chunk, since full prefix hashing per commit would have
quadratic I/O cost. Native indexed GXSI traversal and incremental
checkpoint hashing/assembly are still to be implemented. Tests create
real schema-1/2 Python workspaces, verify tails, prove no truncation on
committed corruption, publish a valid prepared state and finish with
Python independent archive validation. CI pending. No GHX wire change.
