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

## v0.122 — streaming explicit-ID audit and full physical accounting

The Python GHE reader now offers an optional verification visitor.
Like the C++ visitor, its records are provisional until verification
returns successfully; visitor exceptions invalidate the verified flag.
The GHE1..4 wire grammars are unchanged.

The independent-of-container audit_blocks helper accepts a bounded
sequence of physical block descriptors. It rejects every tag other
than 54, wrong block counts and digests, missing/extra records,
nonmonotonic section order, and inconsistent ID or payload accounting.
It computes the ordered-record SHA-256 without materializing a full
raw record block, retaining only the current bounded GHE4 payload,
dictionary and ID page. It returns counts by ID width, exact logical
ID bits, packed ID bytes, stored page bytes, dictionary, directory
and header bytes. Optional per-record validation checks chart
sections and JSON notes in the GHXO integration.

GHXO v3 opening now uses this streaming audit rather than the
full raw-block inverse. The final verified reader independently
checks the builder's accounting before publication. View.audit()
reports prefix framing, sidecar index, trailer and full file bytes
in addition to payload components. audit_explicit_ordinal.py is a
read-only JSON CLI for existing archives:

    python audit_explicit_ordinal.py FILE.ghxo --max-notes 1000000

An optional --expected-record-sha256 HEX checks a trusted ordered
record digest from the original source; an archive's self-contained
hashes alone establish consistency, not external authenticity.
No output report is returned on a failed verification. Empty
archives have no bits-per-note rate rather than a divide-by-zero.

Local Linux/Python tests: 13 methods passed (11 prior GHE
regressions and 2 new audit methods). Four mixed-width blocks of
5003 records each, total 20012 records, checked visitor order,
exact digest, byte accounting, ID widths 1/5/9, wrong tag/count/
digest/order, missing records, budget and visitor failure.
The test explicitly disables full record expansion while auditing.
Exact tested and published Git blobs:
- explicit_id_profile_research.py 16a810b9fc05c74854ed14192b8d466703aff5f5
- explicit_id_audit_research.py df56cda1b38dbebe51639e9a92200cf0c70016b1
- tests/test_explicit_id_audit.py 1dc47045fd970584bd833c14f98c43b16508a565

Single local tracemalloc experiment: 100000 alternating records,
1500000 raw bytes, GHE4 stride 65536, 73-byte payload (28 header,
18 dictionary, 1 directory, 26 stored page bytes). Ordered record
SHA-256 067590aee5a197cecbc32f97555a3750dfd04945be6ba57e560cd59c789e01ff.
Expanded inverse peak Python-traced allocation 3056414 bytes,
streaming audit 41759 bytes; elapsed 1.2755 s and 0.7269 s,
respectively, in that single instrumented run. This excludes
pre-existing inputs and native allocations, is not total RSS,
and compares different tasks (full inverse plus verification vs
verification/accounting without returning reconstructed raw bytes).
No general speed or memory claim. The actual compressed payload
does not change.

Reproduce the measured comparison from repository root with native
zstd/Brotli dependencies available:
    PYTHONPATH=tests python - <<'PY'
    import hashlib,tracemalloc,time
    from test_explicit_id_profile import fixture
    import compact_explicit_directory_research as c
    import explicit_id_audit_research as a
    raw,ids,keys=fixture(100000,2,'cycle')
    wire,_=c.candidates(raw,(65536,))[0]
    digest=hashlib.sha256(raw).digest()
    for name,fn in [('expanded inverse',lambda:c.decode(wire,len(raw))),
                    ('streaming audit',lambda:a.audit_blocks(
                        [(54,len(ids),len(raw),digest,wire)],len(ids),len(ids)))]:
        tracemalloc.start()
        start=time.perf_counter()
        result=fn()
        print(name,tracemalloc.get_traced_memory()[1],time.perf_counter()-start)
        tracemalloc.stop()
    PY

Physical GHXO v3 integration tests now require exact component
accounting, no full raw expansion at opening, trusted digest
rejection, report-copy isolation, and prior version segregation.
Full checkout locally remains blocked by DNS. New integrated
workflow 48978880153 and reference workflow 48978880084 were queued
when inspected; the previous GHE4/native/v3 workflows were also
queued. No complete physical file size or million-note result is
claimed for the pending benchmarks. No native production dispatch,
new codec, engine modifications, or external eligibility claim.

## v0.125 — adaptive explicit-only GHXO v4

GHXO v4 extends v3 with research tag 55 (GHE5). It retains
tag 54 (GHE4), the revision-4 GHX prefix, GHO2 global index
and 24-byte trailer. Only the tag set and trailer version
change. The writer defaults to version 3 for backwards
compatibility; pass version=4 to explicit_ordinal_research.build
to opt in. In v4 a GHE5 transform is selected only when the
complete block payload strictly shrinks relative to GHE4.
Ties keep the original GHE4 bytes. Both representations
have the same individually stored logical IDs, ID widths,
page directory and page data. No entropy-only or count-based
fallback is permitted. V3 rejects tag 55, v2 rejects both
explicit tags, v4 rejects other tags. V4 can legitimately
contain only GHE4 blocks; a v3-to-v4 relabel is not inherently
invalid in that case. Tag/magic pairs must match.

The native ordinal reader recognizes v4 under the existing
opt-in explicit ordinal build flags. Python and native use
the existing GHE5 reader, with the same verification and
lookup bounds. The streaming auditor independently counts
blocks by tag in addition to notes by ID width. View.audit()
returns copies of both count maps. The audit CLI accepts v3
and v4 archives through the same verified view. A payload
saving is not necessarily a whole-file saving, since outer
directory and metadata compression can change.

### Actual local validation

17 unittest methods passed (16 previous methods and the new
adaptive selection/mixed audit method). The latter tested five
5003-note fixtures, 25015 records total, verified exact
record reconstruction, individual ordinal queries, dictionary
and page identity, and rejected mismatched tags, entropy-only
tags and v3 audit of a block set containing GHE5.
Local complete payload measurements, stride 4096:

| Fixture | GHE4 | Selected payload | Tag |
|---|---:|---:|---:|
| identical | 57 | 55 | 55 |
| alternating | 64 | 64 | 54 |
| binary rare | 73 | 73 | 54 |
| uniform 256 | 5258 | 5139 | 55 |
| rare 1024 | 1327 | 1118 | 55 |

Tested/published blob IDs:
- explicit_id_audit_research.py 66b00965ade03c0edccbf5f96cde7f63b7245343
- tests/test_adaptive_explicit_profile.py 7f51c35e85b767086e3522e02eb36f413579050a

The new physical pair test and benchmark --version 4 option
are wired into the explicit ordinal Linux/Windows workflow.
Run 48982273886 and reference run 48982273888 were queued
when inspected. Previous full integration and GHE5 native
cross-platform gates also remained queued. Full checkout
locally remains unavailable because GitHub DNS resolution
fails. No local physical archive or global native compilation
result is claimed for this integration. The measured local
payload results above do not include outer archive bytes.
No production codec registration, engine/fork change or
external record-list eligibility claim.

## v0.127 — opt-in compact-header GHXO v5

The GHXO v5 wrapper retains the revision-4 GHX prefix, GHO2
ordinal index and 24-byte trailer layout. It permits tags
54/GHE4, 55/GHE5 and 56/GHE6; v3 and v4 retain their
previous restricted tag sets. The default writer remains v3.
Pass version=5 to explicit_ordinal_research.build for the
new profile. A v5 writer compares the permitted payloads
and selects by (payload bytes, tag). GHE6 is strictly
smaller than its GHE5 parent under the current header
grammar, so all eligible v5 writer blocks select tag 56.
The reader also accepts earlier permitted explicit tags.
No entropy-only or count-based fallback is allowed.
Tag and payload magic must agree.

Python and opt-in native global ordinal readers dispatch
the GHE6 payload directly, retaining previous validation
and cache bounds. The streaming auditor now accounts for
the actual per-block header size rather than a fixed 28
bytes. Audit output counts blocks per tag and notes per ID
width and sums the physical header, dictionary, directory
and stored page extents. A v5 block with tag 56 is rejected
by v3 and v4, regardless of record digest validity.

Local standalone profile tests: 20 unittest methods passed,
including the new mixed-tag selection/accounting method
(25015 records across five fixtures). This test checks exact
individual IDs and source record reconstruction, original
directory/page identity, mixed 54/55/56 audit, actual header
sizes, incorrect tag/magic, old-profile rejection and digest
failure. Tested and published Git blobs:
- explicit_id_audit_research.py 00f746bdbc56e3d8e6b9bc1cd06076ce08ec39bb
- tests/test_adaptive_ghe6_profile.py 71f7116485171f814b9ff7d2225db70c16664d8c

Local paired measurements: 5003 notes, stride 4096,
complete payload sizes excluding outer archive framing:

| Fixture | GHE4 | v4 selection | v5 selection | GHE6 header |
|---|---:|---:|---:|---:|
| identical | 57 | 55 | 39 | 12 |
| alternating | 64 | 64 | 48 | 12 |
| rare 17 | 140 | 132 | 117 | 13 |
| uniform 256 | 5258 | 5139 | 5126 | 15 |
| rare 1024 | 1327 | 1118 | 1107 | 17 |

All five comparisons improve the v4 payload. The earlier
100000-note GHE6 minimum of 50 bytes is unchanged. No
whole-file savings or full native ordinal run claimed.

The physical archive test now compares v3/v4/v5 for a
6002-note chart, checks exact file accounting and version
relabel rejection. The benchmark accepts --version 5,
including dedicated 100000 identical and 6000 unique note
native parity runs in Linux/Windows CI. Run 48984715339
and reference run 48984715336 queued at inspection; prior
GHE6 native, GHE6 Python and GHXO v4 gates also still
queued. Local full checkout still fails DNS resolution.
Only standalone profile tests and measurements above
were actually run locally in this step. No production
registration, external eligibility or engine/fork changes.
