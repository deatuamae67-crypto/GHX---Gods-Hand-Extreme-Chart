# v0.110 — consolidation, Windows identity regression and native wide entropy

## Confirmed earlier CI

The codec-40 post-merge Windows/Linux gate 48886750644, initial native
ordinal gate 48887219697, mapped gate 48885549726, tag-45 Python
48888802642, native tag-45 48891205079, compact frequency 48891721246,
compact dictionary 48893866111, higher-order 48895092006, wide entropy
48897043401 and compact wide index 48898188703 completed successfully.
The later native indexed 48895540140, native global 48895546294 and
integrated 48895555500 gates also passed at their respective commits.

Reference run 48898188726 passed three matrix jobs but failed the
Windows/Python 3.12 job (242 tests, 12 errors and two skips).
The errors reported archive identity changed in the ordinal readers.
The likely cause is inconsistent os.stat/os.fstat file identity and
metadata values on Windows; the traceback alone does not establish
the exact differing field.

## Identity correction

ordinal_file_identity.py centralizes signature_fd and signature_path.
On Windows both read Win32 FileIdInfo and FileBasicInfo from an open
file handle (128-bit file ID, volume ID, size, last write and change
times). POSIX retains device, inode, size, mtime and ctime. All four
ordinal readers use the same representation. This does not weaken
identity checks to size and time only. Unsupported Win32 information
queries fail closed; immutable files remain required. This is not a
lock against concurrent writers or a cryptographic signature.

The two standalone helper tests passed locally on Linux, covering
matching path/handle/hardlink identities, separate identical files,
same-size changes and truncation. Exact published Git blob identities:
ordinal_file_identity.py bb7a0f15e5208bb5f426edc7a7287d86f2986db1
tests/test_ordinal_file_identity.py 297cb29bb7b39f8b1dfdc0bb53ad296c271c7a69.
Windows validation and full reference regression are pending.

## Native wide tags

IndexedEntropyView accepts 49/50 in addition to 43..48, parsing
the existing wide header, all three frequency modes and both
dictionary modes directly. The entropy stream and checkpoints
remain in the owned or mapped original payload; the wide table uses
65536 uint16_t entries (128 KiB). Narrow codecs keep byte slots.
The existing canonical first-use, normalized frequency, checkpoint,
terminal state, raw extent and SHA-256 verification apply. Tag 49
uses the original 8-byte checkpoints; tag 50 uses adaptive columns.
GHXO v2 now considers 49/50 and retains the original payload fallback.
The forced-indexed fallback fixture now uses 4097 unique keys in one
block rather than 300, which has become eligible. The native tests
cover 257/1024/4096 keys, uniform and concentrated distributions,
all strides, mapped/owned lookup and all model/dictionary modes.
New native and physical integration gates are queued. No new native
speed claim or production promotion.

## Measured prior tag 48 results

CI 48895092006, 100000 notes and local stride 4096:
- order-2 synthetic: best prior payload 25079 B, tag 48 240 B,
  0.01920 bits/note, entropy stream 8 B.
- order-3 synthetic: prior 25079 B, tag 48 385 B, 0.03080 bits/note.
- random64: prior 75269 B beats tag 48 76081 B.
- skewed: prior 1353 B beats tag 48 1393 B.

Complete indexed block payload sizes, not full archives. Selection
must retain earlier codecs when they win. No note multiplicity
instructions or generated records.

New gates: ordinal identity 48965240198; native indexed 48965515455;
native ordinal 48965518589; integrated GHXO 48965522496. All were
queued at inspection. Local full checkout still fails DNS resolution.
No God's Hand engine or fork changes.
