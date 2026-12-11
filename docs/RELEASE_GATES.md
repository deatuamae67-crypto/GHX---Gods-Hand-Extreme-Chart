# Standalone GHX release gates

The engine integration is intentionally deferred. "Finished" means
a documented, tested release with bounded resource use and a stable
interoperability contract, not mathematically optimal compression on
every possible chart. These gates must be evaluated using actual results,
not merely the presence of a test or workflow.

| Gate | State at v0.17 |
|---|---|
| All 20 wire codecs independently decode exact individual records | v0.16 CI passed; rerun for each release |
| Python/native writer, compressed manifests and temporal index | v0.16 CI passed; rerun for v0.17 |
| Source integrity, rollback, count budgets and malformed archives | Existing coverage; further security audit and fuzzing required |
| Native selective editor | Outstanding; Python editor exists |
| THR compatibility | Numbered TBL v1 subset; extras.bin and legacy formats outstanding |
| Bounded streaming scale | 250k end-to-end synthetic regression passed in v0.16 |
| Real chart corpus | Outstanding; compare selected parts with identical notes and metadata |
| Large metadata / index scalability | 65 MiB regression passed; experimental revision 3 Python writer and Python/C++ readers implemented; native writing implemented in v0.19; persistent hierarchy and chart skeleton paging outstanding |
| Reproducible standalone packages | Outstanding; include dependencies, build provenance, checksums and instructions |
| Record-list eligibility | Evaluation deferred until standalone format complete; external approval not guaranteed |

## Validation evidence

Record identity is based on explicit note records, not declared counts.
Compare full ordered records, exact numeric representations and metadata;
retain duplicates. A digest is useful only when computed over decoded
records and independently matched against a trusted input. Resource
benchmarks must report the environment, input size, profile, note count,
wall time and clearly scoped peak memory measurements. Synthetic cases
should include both repetitive and irregular notes. Do not extrapolate
a small synthetic compression ratio to arbitrary files or claim PB-scale
support based on a configurable count alone.

The v0.16 scale harness uses a bounded explicitly written synthetic input
and compares independent decoded record digests with its source. It uses
the fast profile to test streaming and validation, not to measure maximum
compression. The current reader and writer still retain manifest metadata
in memory, so bounded block memory does not imply constant total memory.

## Before 1.0

Freeze a wire specification, publish reproducible fixtures, document
backward compatibility and all supported limits, verify all CLI paths and
failure modes, audit external codec handling, test native distribution
on supported platforms, and validate real charts. Seek external review
of the note-counting model and record-list eligibility separately. Do
not modify the Gods Hand engine until the user expressly authorizes it.


Revision 3 is experimental, not a release gate closure. The flat revision 1/2 readers remain supported. Compare the smallest full archive across compatible representations rather than forcing pagination for small charts. No external list submission before standalone completion.


The native revision 3 two-level query derives summaries in memory under
an explicit budget and falls back to sequential page scans. It does not
increase archive size. This is not a persistent hierarchical directory.


v0.19 adds native direct revision 3 writing and opt-in finite whole-file
layout search in Python and C++. This does not close the scalability gate:
root skeleton paging, persistent hierarchical access, real-chart benchmarks
and standalone tool parity remain outstanding. Repeated candidate encoding
costs additional time; the best tested complete file, not a theoretical
minimum, is selected. External evaluation and engine integration remain deferred.


v0.20 adds adaptive block segmentation and finite fixed/adaptive full-file
comparison. This is an encoder improvement only, not a new codec or a
closure of the real-chart, security, native editor or scale release gates.


v0.21 introduces codec 20 and keeps v20-absolute as the preceding codec
search. All 21 codec IDs require cross-language conformance before the
standalone release. A compression improvement on targeted synthetic
fixtures is not a substitute for real-chart comparisons or audit.


v0.22 adds two compact LZMA2 codecs (IDs 21–22). All 23 codec IDs must
pass cross-language conformance before the standalone release. The matched
synthetic THR benchmark is not the outstanding real-chart corpus gate.


v0.23 adds patched numeric residuals (codec 23). Conformance of all 24
codec IDs and real-chart comparison remain release requirements. The
encoder improvements do not by themselves close the standalone release
gates; no engine integration or external list evaluation is performed.


v0.24 adds compact binary directories (codec 24) with no change to
individual note semantics. Cross-language conformance of all 25 codec
IDs and the outstanding real-chart and extreme-scale release gates are
still required. The new framing does not remove outer integrity checks.


## v0.25 — experimental compact physical blocks

Revision 4 retains the paged directory and full SHA-256 but replaces the
52-byte BLK1 header by a 35..40 byte header. The payload length follows
from block offsets. Python and native pack support --compact-blocks;
--optimize-headers compares complete paged layouts. Python reframe
converts between revisions 3/4 without recompressing notes. Defaults
remain unchanged. See [compact framing specification](COMPACT_BLOCKS.md).


## v0.26 — multi-field context prediction

Codec 25 conditions numeric predictors on the current lane, optional
exact suffix and optional previous lane. It preserves all existing
record and integrity semantics. Absolute adds sixteen candidate modes;
v25-absolute excludes the new ID. See [multi-field specification](MULTIFIELD.md). Synthetic compression tests do not close real-chart or scale gates.


## v0.27 — shared preset models

Codec 26 adds eight immutable rANS models to the compact column
directory. Blocks remain independently decodable, with no external
model table or prior-block state. Absolute compares the new candidate;
v26-absolute retains the previous codec set. See [PRESET.md](PRESET.md). Archive-trained models, real charts, extreme-scale and security gates remain open.


## v0.28 — archive-trained statistical models

Experimental revision 5 and codec 27 store a shared bank of five
trained rANS frequency tables in the authenticated root. Python
train_models.py compares the entire candidate against its revision 4
source. The native reader supports independent block decoding using
the bank; native training/writing remains outstanding. See [TRAINED.md](TRAINED.md). No change to prior codecs or default writers.


## v0.28.2 — corpus and scale audit

The regional experiment found no benefit from extra banks in its Windows fixtures; no revision 6 is introduced. See [CORPUS_AUDIT.md](CORPUS_AUDIT.md) for a streaming source-identity and matched THR comparison tool and a million-note regression target. Gates remain open until actual results and real inputs are available.


## v0.29 — experimental section metadata pages

Revision 6 pages the section skeletons using a separate hashed directory.
Python direct pack and selective reading avoid materializing all sections;
full chart access and restore still materialize them. Native parity and
trained-bank integration remain outstanding. See [SECTION_PAGES.md](SECTION_PAGES.md).


## v0.29.2 — native section metadata writing

Native pack now accepts --section-rows to write revision 6 incrementally.
It verifies the exact section page sequence and ordered individual note
records before publishing. See [SECTION_PAGES.md](SECTION_PAGES.md). Combining trained models with section paging remains outstanding; no new revision or codec is introduced.


## v0.30 — combined section paging and trained models

Experimental revision 7 combines the existing section pages and shared
trained model bank. Python train_models.py accepts revision 6 sources
and selects by complete file size. Native reading and Python global
section/training search are supported. Native training remains pending.
See [COMBINED.md](COMBINED.md). No new codec or change to earlier revisions.


## v0.30.1 — full revision corpus comparison

The corpus audit now measures revisions 6 and 7 alongside the previous
layouts, including forced trained candidates even when they lose.
The reference source digest, exact chart skeleton and optional native
raw-record verification remain required for every candidate. This is
additional audit tooling, not a new wire revision or proof of real-chart
superiority; actual real-chart results remain outstanding.

## v0.31 — native JSON training and direct revision 5/7 writing

C++ now implements codec 27 encoding, bounded block histogram training,
overflow-safe integer normalization, immutable worker model banks, and
full-file selection. Native JSON training produces validated revision 4/6
and 5/7 files from the same fingerprinted source. Python/C++ conformance
and release gates require actual successful CI results. Native training of
an existing archive, global layout training search, real-chart evaluation
and remaining security/scale gates are not closed by this change.

## v0.31.1 — native archive-to-archive training

Native `train` accepts revision 4/6 archives and writes revision 5/7
candidates without changing note block boundaries or compressed section
pages. Complete-file selection and independent fallback copies are
implemented. Native global layout search with training, external corpus
evidence and outstanding release gates remain open. Conformance depends
on actual successful CI results.

## v0.32 — native global trained layout search

Native optimization compares complete revisions 1–7 across specified
block targets, section widths, page layouts, and fixed/adaptive segmentation.
The trained variants preserve their baseline segmentation. Candidate count
and selected layout are reported. This does not close real-corpus, extreme
scale, independent security audit or distribution gates; actual CI results
remain required.

## v0.33 — optional persistent hierarchy

Native GHXI v1 build/verify/selective query is implemented without changing
GHX revisions. An explicitly trusted, previously validated pair permits
query opening without a full directory scan. The sidecar is optional and
its size must be reported separately. Embedded hierarchy, Python production
query parity, real-scale results and external review remain outstanding.
See [HIERARCHY.md](HIERARCHY.md).

## v0.34 — integrated hierarchy and Python parity

Optional GHXH v1 envelope embeds exact GHX and GHXI byte regions, with
explicit native/Python build, verify, extraction and selective queries.
Cross-language conformance tests exercise both producers and consumers,
including exact raw-record output. Legacy readers reject the envelope;
extract the ordinary GHX for other operations. CI results and real-scale
measurements remain necessary. No new note codec or core revision.

## v0.35 — native selective editor

All seven GHX revisions support original-ordinal insert/delete/replace,
byte-exact unchanged physical blocks, section pages and retained model
banks. The editor verifies the complete source and result, so it avoids
unnecessary recompression but not complete record validation. GHXH is
edited through extraction and subsequent re-indexing. CI conformance and
real-scale benchmarks remain required. See [NATIVE_EDIT.md](NATIVE_EDIT.md).

## v0.36 — adaptive regional model research

The cost experiment adds explicit per-block and per-column bank selection,
charges selector bytes and complete container metadata, and supports
section-paged revision 6 baselines. Both inverse paths check exact records.
No experimental codec or revision is published. See [REGIONAL_ADAPTIVE.md](REGIONAL_ADAPTIVE.md).

## v0.37 — higher-order predictor research

Finite-difference orders 3/4, per-scale and lane-conditioned states, and
128-row adaptive order selection are measured in complete hypothetical
archives. No new production codec is introduced. See [PREDICTOR_RESEARCH.md](PREDICTOR_RESEARCH.md).
Regional v0.36 CI passed on Windows/Linux: one synthetic section-paged
regime-shift fixture saved 224 bytes relative to the single-bank candidate;
other fixtures did not establish gains. Production integration remains gated.

## v0.38 — structural overhead research

Compare four reversible trained-bank encodings and three grouped page
directory widths, charging all serialized bytes and retaining full
SHA-256 at every existing integrity boundary. No production format
change. See [OVERHEAD_RESEARCH.md](OVERHEAD_RESEARCH.md).
The v0.37 predictor tests and v0.35 native/reference conformance passed
on Windows/Linux; synthetic Absolute predictor gains justify continued
research, not automatic production adoption.

## v0.39 — codec 30 production candidate

Python/C++ high-order predictors and independent streaming inverse,
Absolute integration, v38-absolute compatibility, and forced mode
conformance are implemented. IDs 28/29 remain research-only. The seven
container revisions are unchanged. See [PREDICTOR_CODEC.md](PREDICTOR_CODEC.md).
Actual CI and real corpus evaluation remain release requirements.

## v0.40 — revision 8 grouped directories

Python/C++ conversion, independent validation, selective access, base-layout restoration and opt-in global candidate comparison are implemented. All existing SHA-256 boundaries retained. See [GROUPED_DIRECTORY.md](GROUPED_DIRECTORY.md). Conformance tests and actual corpus/scale evidence remain release requirements; native direct editing/training of grouped archives requires conversion to base layout.

## v0.41 — revision 8 workflow integration

Direct grouped output for native selective editing and Python/native archive training, cross-language hierarchy conformance, and a dedicated one-million-explicit-note scale job are implemented. The grouped writer spools directory payloads to disk; group entries and decompressed pages remain bounded. Results and resource measurements must be taken from actual completed CI jobs. This does not certify multi-billion/trillion-note archives or external record eligibility.

## v0.42 — large-offset and uint64 audit

Uniform uint64 note-budget policy in Python validators/readers, native
64-bit file-position requirements, explicit large-file spool rewind,
15 sparse seek/rejection cases and a dense stored-block harness.
See [LARGE_SCALE.md](LARGE_SCALE.md). CI runs sparse and 16 MiB dense
smoke tests; >4/64 GiB real dense files and trillion-note scale are not
certified by these tests.

## v0.43 — security audit initiation

Decoder entry-point bounds, deterministic 29-codec differential mutations,
all eight archive revisions and grouped hierarchy corruption, and opt-in
Clang ASan/UBSan/libFuzzer workflow. See [SECURITY_AUDIT.md](SECURITY_AUDIT.md).
The v0.41 million-note grouped scale job passed: source 15,450,434 bytes,
trained GHX 2,805,746 bytes, matching ordered record digests in Python/C++.
Peak Python harness RSS 30,048,256 bytes excludes child processes.
Security campaign results pending; no blanket certification.

## v0.44 — deeper fuzzing

Native model-bank validation applies to all five rows, regardless of
selected subcodec. Added model-bank and full-container ASan/UBSan
libFuzzer targets with deterministic resource rejection tests. The
v0.42 15 sparse positioning cases and 16 MiB dense test passed; physical
4/64 GiB scale remains untested. New campaigns require completed CI.

## v0.44 — sanitizer dependency fix and expanded fuzzing

Initial security run failed on RapidJSON lazy-stack null pointer arithmetic. Applied build-local guarded stack fix without suppressing UBSan; rerun required. Added trained bank and archive/hierarchy coverage-guided campaigns, deterministic seed banks and resource boundaries. The v0.42 sparse offset/uint64 suite and dense 16 MiB smoke passed; native v0.39 conformance passed both platforms. Dense >4/64 GiB and full security certification remain open.

The v0.42 sparse offset and 16 MiB dense test and v0.41 native Linux/Windows conformance passed. The first 25,000-codec fuzz campaign completed, but the deterministic archive phase found RapidJSON lazy-stack UB. The build-local compatibility patch passed the subsequent security workflow (48378759993). Three-way direct mutation comparisons and lexical JSON/edit-plan fuzzing now extend that evidence; the new workflow is pending.

## v0.44 — measured security result and regression repair

Security run 48379608014 at b590d7d passed: 1,073 three-way codec comparisons, 229 archive cases, 60 model-bank cases (12 valid and 48 invalid), nine expansion-boundary cases and 70,000 coverage-guided executions. No decoder divergence was reported. Earlier reference runs failed in the independent revision 8 layout enumeration test because the test supplied section_rows=0 instead of None for unpaged sections. The regression now uses None and reproduces the optimizer's actual compact reframe path. A focused Linux/Windows workflow is provided; the corrected complete suite must still pass before a release. The security evidence does not establish safety for arbitrary inputs or large dense archives.

## v0.45 — standalone distribution preparation

Python wheel/sdist metadata, unified all-revision streaming export/validation and CMake installation/versioning. The corrected revision 8 exact layout enumeration passed Linux/Windows (48380305359). Package smoke tests, dependency inventories and license review remain release gates. No project license is assigned by this change.

Added deterministic ZIP assembly, dependency inventory, Windows runtime DLL collection and out-of-checkout installed wheel/native bundle smoke workflow. Actual workflow results pending. Linux uses system libraries, Windows bundles the UCRT64 non-system dependencies. No final release yet.

Real corpus inventory: five engine-repository chart groups identified at pinned upstream commit, all with extremely large declared note totals; two exceed uint64. No comparable GHX sizes or independently expanded counts claimed. The corpus audit now optionally includes actual revision 8 candidates for every base 4–7, checks ordered digest and metadata. See [REAL_CORPUS_PLAN.md](REAL_CORPUS_PLAN.md).

## v0.46 — extreme redundancy research

Distribution snapshot 48383033531 passed Windows/Linux, and corrected reference suite 48380305168 passed. New focused existing-codec and research-only GXR0 byte envelope benchmark checks actual note digests and complete archive sizes; no GHX wire change. See [REDUNDANCY_RESEARCH.md](REDUNDANCY_RESEARCH.md). Measurements pending.

## v0.47 — selective multi-block research

v0.46 redundancy CI passed, with 606-byte GXR0 envelope for 100,000 identical explicit notes; ordinary focused GHX 788 bytes. Absolute not tested at that scale. Experimental GXS0 adds a fixed authenticated directory and bounded seekable byte reader compatible with existing Python ordinary GHX readers, plus exact restoration and selective-access measurements. No official wire changes. See [SEEKABLE_RESEARCH.md](SEEKABLE_RESEARCH.md); new CI pending.

## v0.48 — high precision entropy research

v0.47 selective multi-block research passed both platforms. Experimental precision 12/16/20/24 byte rANS, independent inverse, exact whole-file hypothetical size accounting and rare-exception fixture. Tag 31 is reserved only in research counting sinks, not emitted. See [PRECISION_RESEARCH.md](PRECISION_RESEARCH.md). CI results pending.

## v0.49 — contextual precision

v0.48 high precision research passed; hypothetical gains on 100k focused fixtures (55/104/118/1734 bytes for identical/stacks/periodic/irregular), none on skewed or small Absolute. New context-conditioned byte rANS with bounded model banks and independent inverse; exact container cost accounting for research tag 32 only. See [CONTEXT_PRECISION_RESEARCH.md](CONTEXT_PRECISION_RESEARCH.md). CI pending; no new official codec.

## v0.50 — shared models and cross-column prediction

v0.49 context research and reference tests passed. Context added a 962-byte hypothetical gain in the 20k irregular case; other reductions came from order-zero. New research tag 33 tests all 52 partitions of five columns and existing fixed/lane-conditioned predictor streams, with independent group inverse and complete cost accounting. See [SHARED_MODELS_RESEARCH.md](SHARED_MODELS_RESEARCH.md). CI pending; no official format change.

## v0.51 — unified entropy promotion gate

v0.50 shared-model research passed, with hypothetical focused-baseline improvements on stacks, periodic and correlated inputs; no gain on 1,500-note Absolute. Unified research tag 34 charges dispatch overhead and compares all three research families and existing production against larger native Absolute files. No official codec promoted yet. See [UNIFIED_ENTROPY_RESEARCH.md](UNIFIED_ENTROPY_RESEARCH.md). CI pending.

## v0.52 — exact-window production encoder cache

v0.51 promotion gate and reference tests passed; all ten comparisons retained native Absolute. Tags 31–34 remain research-only. Python flat/paged and native writers now reuse exact consecutive input-window compression results, while writing every physical block in full. Independent output equivalence and worker-order tests added. See [WINDOW_CACHE.md](WINDOW_CACHE.md). CI pending; no wire-format change.

## v0.53 — decoded-window reuse

v0.52 reference and 16 other workflows passed; native cache conformance failed on a missing flat-validator digest field, not a demonstrated archive mismatch. Added ordered SHA-256 to flat validation, exact compressed-byte cache in both readers and independent validators, and repeated-block corruption regression. Every physical hash and individual record is still checked. Native/Python reruns pending. No new revision or codec.

## v0.54 — bounded parallel validation

v0.53 exact-cache regression and sanitizer/fuzzing passed; native conformance and full reference reruns were still running when inspected. New opt-in native validate/records parallel path uses a single archive reader, 1..4 workers, explicit 16..256 MiB compressed/decoded queue buffer budget, every physical hash and note verified, and ordered caller-thread callbacks. Independent digest and corruption conformance for revisions 1–8 added. See [PARALLEL_VALIDATION.md](PARALLEL_VALIDATION.md). New CI pending; no wire change.

## v0.55 — resumable fixed-window compression

v0.53 all 20 workflows passed; v0.54 security and native section pages passed, remaining native/reference runs in progress at inspection. Python resumable pack uses a source/settings-bound journal, per-frame raw and stored hashes, fsynced appends, exact source replay, partial-tail recovery, exclusive lock and independent final validation. Supports 3/4/6/8 (base 4/6), no wire changes. See [RESUME.md](RESUME.md). CI pending; no native resume, adaptive or trained recovery yet.

## v0.56 — native resume

v0.54 all four workflows passed; ordered parallel records and validation confirmed on revisions 1–8 on Windows/Linux. v0.55 Python resume tests failed due to samefile on a nonexistent destination; path check corrected. Native fixed-window checkpoint callback, durable GXNJ journal, exact source replay, pause, tail recovery and no-overwrite publication implemented; dedicated native comparison against uninterrupted output added. See [RESUME.md](RESUME.md). CI pending; no parallel/adaptive/trained resume or faster source replay yet.

## v0.57 — native whole-window recovery

v0.56 all five workflows passed, including Python and native resume. Added GXNJ v2 whole-window checkpoints with adaptive partition recovery and ordered commits for up to four native workers; v1 fixed single-worker remains compatible. Recovery validates every physical frame against source bytes and record boundaries. New tests compare uninterrupted output, worker switches, pause, partial and corrupt tails. See [RESUME.md](RESUME.md). CI pending; faster source replay and Python adaptive resume not yet implemented.

## v0.58 — Python adaptive recovery

Native v0.57 conformance was still running at inspection. Python GXRJ v2 now commits whole selected partitions, recovers exact source slices, rebuilds temporal bounds and rejects incomplete coverage or corrupt frames; fixed GXRJ v1 unchanged. Tests added for ordinary/grouped layouts and multi-frame tail rollback. Documented parser-state constraints; no faster source replay implemented. See [RESUME.md](RESUME.md). CI pending.

## v0.59 — source-bound staging

v0.58 Python resume workflow passed on both platforms; other native/reference runs still in progress at inspection. Added GXST v1 explicit-record staging, source binding, integrity-checked event replay and optional staged resume with existing GXRJ journals. No JSON structural reparse required during staged resume; source hashing and ordered stage replay remain necessary. See [STAGING.md](STAGING.md). CI pending; no random-position or native stage support yet.

## v0.60 — native stage replay

v0.59 Python staging and resume workflow passed on both platforms; remaining reference/native runs were still in progress at inspection. Native GXST v1 consumption and GXNJ v3 stage-bound checkpointing implemented, including fixed/adaptive and 1..4 workers. Tests cover ordered canonical record digest, pause and recovery, stage corruption and Python interoperability. See [STAGING.md](STAGING.md). CI pending; no random-access resume or wire change.

## v0.61 — stage ordinal index

v0.59 staging, adaptive and distribution workflows passed; v0.60 native tests queued at inspection. Added GXSI v1 separate index with bounded event-boundary scan, full source/stage/index verification, binary-search note ordinal lookup and selective chunk hash verification under explicit trusted-index precondition. Python CLI and tests added. See [STAGE_INDEX.md](STAGE_INDEX.md). CI pending; compression restart at an intermediate position remains open. No GHX wire change.

## v0.62 — indexed persistent prefix recovery

v0.57 and v0.60 native/reference conformance passed. v0.61 stage index tests failed before indexing because the fixture omitted the closing song.notes bracket; corrected. Python GXSI-chunk prefix resume retains physical frames, row logs and durable state, validates committed hashes and truncates uncommitted tails, skips completed chunk compression, rebuilds final metadata and independently validates all notes. See [PREFIX_RESUME.md](PREFIX_RESUME.md). CI pending; native implementation and persisted compressed page spools still open. No GHX wire change.

## v0.63 — persistent compressed page spools

v0.62 all five workflows passed, including corrected GXSI and indexed prefix recovery. Opt-in schema-2 prefix workspace persists completed block/section page bytes and directory entries, hashes all committed streams, restores bounded incomplete page rows and uses exact GXSI event callbacks for metadata. Schema 1 preserved. Final independent record and section digest checks remain. See [PREFIX_RESUME.md](PREFIX_RESUME.md). CI pending; C++ port and measured throughput pending. No GHX wire change.

## v0.64 — native indexed compression backend

v0.63 all four workflows passed. Added C++ explicit-record chunk encoder (ordered parallel fixed/adaptive compression, verified physical frame and index row output), optional native backend for existing persistent Python prefix/page workspace and executable binding. Tests cover resumed output identity across workers, rollback, independent record digest and completed chunk reuse. See [PREFIX_RESUME.md](PREFIX_RESUME.md). CI pending; fully native checkpoint management and measured performance remain open. No GHX wire change.

## v0.65 — persistent native session

v0.64 resume, adaptive and native section workflows passed; full native/reference still running at inspection. Added bounded binary half-duplex native session and default pipe transport, retaining file transport. New tests cover transport identity, child failure rollback, protocol rejection and completed recovery without child launch. Added timed 16k-note comparative benchmark, no speedup claimed before results. See [PREFIX_RESUME.md](PREFIX_RESUME.md). CI pending; fully native checkpoint manager remains open. No GHX wire change.

## v0.66 — persistent native worker pool

v0.65 five workflows passed, benchmark archives identical on Windows/Linux. Pipe transport reduced observed total interrupted packing time at 4 workers by 20.0% Windows and 4.8% Linux. Added persistent native PrefixChunkEncoder pool, bounded ordered tasks, shared immutable raw buffers and no-copy physical frame verification. New comparison against async-window control checks exact protocol responses and timing. CI pending; no pool speedup claim and fully native checkpoint manager remains open. See [PREFIX_RESUME.md](PREFIX_RESUME.md).

## v0.67 — eliminate redundant stage scans

v0.66 native/reference passed; separate section scale CI failed before compilation because apt could not locate dependencies on the runner. Pinned that workflow to Ubuntu 24.04; rerun pending. Pool benchmark 24 requests/17406 notes gave 14.3% Windows and 14.1% Linux reduction vs async at four workers, exact response identity. Added authenticated bounded chunk snapshots, eliminated redundant Stage pre-scan in full index verification, fused final stage/record hashing with transactional replay. Final independent GHX and source fingerprint checks preserved. CI pending; fully native checkpoint manager remains open. See [PREFIX_RESUME.md](PREFIX_RESUME.md).

## v0.68 — native workspace transaction primitives

v0.67 resume, adaptive and native section scale workflows passed (Ubuntu 24.04 correction confirmed); native/reference still running at inspection. Added native checkpoint verify/recover/commit with schema-1/2 state parsing, all-stream validation before rollback, monotone prepared-state transaction and platform sync/replace. Tests cover real Python workspaces and independent archive completion. See [NATIVE_CHECKPOINT.md](NATIVE_CHECKPOINT.md). CI pending; full native indexed compression orchestration and larger performance benchmarks remain open. No GHX wire change.

## v0.69 — native GXSI reader

v0.67 all five workflows passed. v0.68 reference, distribution, security and native section workflows passed; full native conformance running at inspection. Added native StageIndex with bounded snapshots, 64-bit ordinal lookup, full binding/event verification and exact binary record export; interoperability and corruption tests. Native validates note/metadata shape but does not check Python canonical reserialization. See [STAGE_INDEX.md](STAGE_INDEX.md). CI pending; incremental native checkpoint hash maintenance and full native indexed writer remain open. No GHX wire change.

## v0.70 — native incremental indexed prefix advancement

v0.68 all five workflows passed. v0.69 security, distribution and native sections passed; native/reference in progress at inspection. Added checkpoint-advance for existing native-backed schema-1 workspaces, direct GXSI traversal and persistent C++ compression pool, retained SHA contexts and incremental atomic prefix/row state commits. Tests check exact archive parity and hash byte counts. Schema-2 page persistence and fully native initialization/finalization remain open. See [NATIVE_CHECKPOINT.md](NATIVE_CHECKPOINT.md). CI pending, no GHX wire change.

## v0.71 — autonomous schema-1 native lifecycle

v0.69 all five workflows passed. v0.70 reference and native section workflows passed, full native CI running at inspection. Added checkpoint-init/finalize using native StageIndex and Writer prefix adoption, Python-compatible state, exact physical prefix copy, native directory and metadata reconstruction, full candidate record/section/root validation and no-overwrite publication. Tests cover four ordinary paged layouts and interoperability. CI pending; GXST/GXSI creation and native schema-2 persistence remain open. No GHX wire change.

## v0.72 — native GXST/GXSI creation

v0.70 all three workflows passed; v0.71 native section workflow passed, reference/native full CI running at inspection. Native stage-build streams individual notes and skeletons, emits both auxiliary files with exact hashes and verifies the pair before publication. Native schema-1 source-to-archive lifecycle implemented; no Python runtime required on that path. Native lexical spellings may differ from Python canonical stage verification. CI pending; schema-2 native persistence, resumable stage creation and larger scale benchmarks remain open. No GHX wire change.

## v0.73 — native schema-2 persisted pages

v0.71 and v0.72 all three workflows each passed. Added opt-in schema-2 native initialization, incremental append/hash for all seven streams, bounded pending-page restoration and native finalization using existing compressed page bytes. Tests cover grouped/ordinary layouts, Python finalization, corruption and physical reuse. CI pending; resumable stage building and larger benchmarks remain open. No GHX wire change.

## v0.74 — resumable native staging

v0.73 all three workflows passed. Added opt-in GXSJ v1 private workspace for stage-build, complete-chunk checkpoints, SHA-256-bound source cursor, verified prefix recovery and direct source seek inside note arrays or at section boundaries. Rebuilds hash contexts/table from committed event bytes; no reparse of completed source notes. Full final validation preserved. Tests check exact pair identity and corruption rollback. CI pending; larger-scale timing and crash tests remain open. No GHX wire change.

## v0.75 — end-to-end native scale and process termination

v0.74 native section workflow passed; native/reference in progress at inspection. Added native_pipeline_scale.py, direct/staged rev6 comparison, actual child termination and checkpoint recovery during staging and packing, independent ordered digest validation, sampled child RSS and logical disk footprint, phase timings and JSON report. Dedicated Ubuntu CI defaults to 1M; manual 10M/100M options, not certified yet. See [NATIVE_PIPELINE_SCALE.md](NATIVE_PIPELINE_SCALE.md). No wire change. CI pending.

## v0.76 — native Absolute parameter search

v0.75 1M real process kill/recovery benchmark succeeded: resumed 5719061 B, 5.719061 B/note, sampled native RSS 30552064 B, exact ordered digest; see NATIVE_PIPELINE_SCALE.md. v0.74 sections passed, other workflows in progress at inspection. Native Absolute adds bounded existing-wire Zstd and raw LZMA2 parameter candidates; baseline preserved for fixed-block comparisons. Native/Python independent inverse and whole single-block archive parity tests added. CI pending, no measured tuning gain yet. 10M/100M still unexecuted. No GHX wire change.

## v0.77 — explicit record dictionary research

v0.76 Linux tuning test passed at inspection; full native/reference still running, tuning gains not yet retrieved. Added hypothetical tag 35 with exact full-record or note dictionary and at least one ID bit per explicit note before ordinary byte compression; no counts replacing records. Two bounded inverses, corruption tests and full ordinary/grouped archive counting gate versus current native Absolute, 20k and 100k synthetic fixtures. No production codec change or published experimental archive. See [RECORD_DICTIONARY.md](RECORD_DICTIONARY.md). CI pending.

## v0.78 — codec 35 development production integration

v0.74, v0.76, v0.77 all workflows passed. v0.77 whole-file counting gate demonstrated 414 -> 394 B (20k identical) and 449 -> 412 B (100k identical), ties for other fixtures. v0.76 tuning gave no size reduction in either platform's five 4k fixtures. Added ordinary codec 35 to Python/C++ Absolute candidate search, independent validation, resume allowlists, packaging and differential security seeds. Actual cross-language file tests pending. No new GHX container revision, but older decoders do not support the new ID. 30 production codec IDs in development, not yet certified. No external acceptance claim or engine integration.

## v0.79 — native fixture correction and field dictionary research

v0.78 15/16 workflows passed (including sanitizer fuzzing and distribution); native fixture failed on both platforms due to missing section metadata. Corrected fixture section count; rerun pending. Added hypothetical codec 36 with five explicit field-ID streams, direct/XOR variants, bounded raw/DEFLATE/LZMA2 and two independent inverses. Complete hypothetical file accounting vs current Absolute including codec 35. No production codec 36, no container revision change, no measured gain yet. See [FIELD_DICTIONARY.md](FIELD_DICTIONARY.md).

## v0.80 — shared record dictionary research

v0.79 both dictionary gates passed. Tag 36 replaced zero blocks in seven cases, so remains experimental. Native Absolute baseline confirms actual 394 B/20k and 412 B/100k identical records with codec 35 available. Native/reference conformance still running at inspection. Added hypothetical tag 37, bounded cross-block training, full bank cost, explicit per-row IDs and two inverses; full ordinary/grouped counting gate with smaller block targets and repeated vocabulary fixture. No official codec or revision change. CI pending. See [SHARED_RECORD_DICTIONARY.md](SHARED_RECORD_DICTIONARY.md).

## v0.81 — partial shared dictionaries and expanded block-target gate

v0.80 shared dictionary gate passed with significant hypothetical gains at fixed small block targets; strongest repeated-vocabulary case 84974 -> 19261 B (20k). v0.79 reference and dictionary gates passed, native still running. Added hypothetical tag 38 literal escape per record, two inverses and corruption tests. Expanded comparison against actual native Absolute at 64 KiB/256 KiB/8 MiB, outlier fixtures, ordinary/grouped full accounting. No promotion or global optimum claim; CI pending. No GHX wire change. See [PARTIAL_RECORD_DICTIONARY.md](PARTIAL_RECORD_DICTIONARY.md).

## v0.89 — codec 40 production promotion candidate

The v0.87 multialphabet gate passed: ternary skew 100k 2014 -> 1576 B; contextual 64-key 100k 52030 -> 50846 B; uniform fixtures did not improve. These are hypothetical complete archive sizes. The v0.88 C++ opt-in gate passed all five fixtures with equal best Python and native payload sizes (66 B for the 100k rare-symbol fixture); CLI timing is not comparative throughput. Codec 40 production dispatch, Python module, independent validator, native encoder/decoder, checkpoint allowlists, packaging and differential security seeds are staged on research/codec40-production-gate. Dedicated actual archive and resume conformance on Linux/Windows pending. Main retains 30 development production IDs; candidate branch has 31. No promotion or external eligibility claim, no engine integration, no global O(1) ordinal access.
