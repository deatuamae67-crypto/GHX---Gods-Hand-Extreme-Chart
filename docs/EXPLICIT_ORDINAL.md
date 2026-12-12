# v0.120–v0.121 — native GHE reader and explicit-only GHXO v3

## Native payload reader (v0.120)

ExplicitIdView reads GHE1..GHE4 in owned or bounded mapped mode.
It keeps dictionary storage stable and caches one decoded ID page
(maximum 96 KiB of ID data). It supports all six generic byte codecs
and the bounded two-layer grammar, validates output and intermediate
lengths, padding, offsets, first-use order and SHA-256. Brotli native
allocations are additionally capped at 64 MiB per decoder instance.
Dictionary and other codec working memory are additional. Mapped
sources must remain immutable; POSIX does not prevent external
truncation. The object is not thread-safe or reentrant.

Local C++17 compilation with -Wall -Wextra -Wpedantic succeeded.
After the streaming visitor change, the locally compiled native
reader and CLI passed the updated native_explicit_id.py at 5003
notes per fixture: 95 payloads, 19760 exact ordinal queries,
669 rejected invalid cases; all six single codecs, raw mode and
16 shrinking two-layer modes exercised. The final tested Git blobs:
- native/include/ghx/explicit_id_research.hpp f7f7897dcf080856d0ab41e01ae16d597b447734
- native/src/explicit_id_research.cpp 2efa03f47765f50978a5cff46fcb9d65f6c1b926
- native/tests/explicit_id_research_test.cpp ea4e52f4f35d1c59cb7887a01278e14a36552394
- tests/native_explicit_id.py 667c4537968ad5d90e0f13e8d563557b26b01193

The verification visitor is for internal streaming checks and is
called before the final digest comparison. Callers must not treat
visited records as authenticated until verification returns.
The new CLI checks visitor count and nonempty note data.

## Explicit-only physical archives (v0.121)

GHXO v3 is a separate research wrapper with revision-4 GHX prefix,
GHO2 global ordinal index and existing 24-byte GHXO trailer layout
(version=3). Every physical block must use research tag 54 and
contain a GHE4 payload. The v2 writer is unchanged; v2 rejects tag
54 and v3 rejects all other block tags. This prevents a mixed
entropy/explicit archive being silently accepted as strict.
No production codec registration or engine modification.

The Python builder accepts a validated untrained non-section-paged
GHX revision 3/4 source. It splits each raw input block into
contiguous pieces of at most 4 MiB raw record data and 4096 distinct
exact section/note keys. This keeps dictionary and fixed-width ID
payloads within the existing 8 MiB block limit. It does not merge
source blocks. Each piece encodes one nonempty ID per occurrence,
including singleton alphabets. If no eligible representation is
available the builder fails instead of falling back. It checks
per-block counts, raw digests, source identity, root metadata,
ordered record SHA-256 and full locator agreement before atomically
publishing a new file via a hard link. Existing destination is
rejected. Returns exact source, prefix, index, payload and full
physical byte counts, logical ID bits and packed ID bytes.

The Python global view verifies the prefix one bounded raw block at
a time at opening. A query uses only the target GHE4 payload and one
ID page; no whole raw block expansion is needed for the query.
The opt-in native ordinal reader verifies the prefix with the
streaming explicit visitor, checking note JSON, section order,
global SHA-256 and all locators. It re-verifies a new target block
on a cold block miss and caches the mapped view. Warm queries in a
cached block bypass the global locator scan. The global locator
otherwise reads at most its configured stride of block headers.
Verification remains linear. Page decompression and copying note
bytes are not constant-time in their input lengths.

Build flags:
    -DGHX_ORDINAL_RESEARCH=ON -DGHX_EXPLICIT_ID_RESEARCH=ON -DGHX_EXPLICIT_ORDINAL_RESEARCH=ON

The new explicit ordinal gate includes 100000 alternating notes,
6000 unique notes (alphabet reblocking), and on Linux 1000000
identical notes; complete physical bytes, exact record digest,
Python and native queries, version relabeling, truncation,
trailing bytes and note-budget rejection. It also runs prior v2
integration tests. These new archive tests are configured, not
yet reported as passing. Workflow 48977749857 queued at inspection.
Native explicit regression gate 48977533754 also queued.

Previous GHE1 and GHE2 Windows/Linux workflows 48972222085 and
48972830218 passed; GHE3 Linux 48973495543 passed. GHE4 48974830472
and native cross-platform 48976999234 were queued at inspection.
Local full repository checkout remains blocked by DNS. Standalone
native payload tests are not full physical GHXO integration tests.

The strict profile guarantees individual nonempty logical IDs
before generic compression, not individually identifiable physical
bit intervals after compression. External record-list eligibility
is not established. All size results must distinguish payload from
physical archive. No new physical size measurement claimed before
the actual archive benchmark runs.
