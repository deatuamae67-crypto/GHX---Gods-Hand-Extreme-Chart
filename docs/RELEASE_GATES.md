# Standalone GHX release gates

The engine integration is intentionally deferred. "Finished" means
a documented, tested release with bounded resource use and a stable
interoperability contract, not mathematically optimal compression on
every possible chart. These gates must be evaluated using actual results,
not merely the presence of a test or workflow.

| Gate | State at v0.16 |
|---|---|
| All 20 wire codecs independently decode exact individual records | Prior v0.15 CI passed; rerun for each release |
| Python/native writer, compressed manifests and temporal index | Implemented; v0.16 regression CI required |
| Source integrity, rollback, count budgets and malformed archives | Existing coverage; further security audit and fuzzing required |
| Native selective editor | Outstanding; Python editor exists |
| THR compatibility | Numbered TBL v1 subset; extras.bin and legacy formats outstanding |
| Bounded streaming scale | Existing 100k synthetic validation; new 250k end-to-end regression scheduled in CI |
| Real chart corpus | Outstanding; compare selected parts with identical notes and metadata |
| Large metadata / index scalability | Existing 64 MiB manifest cap; design and benchmark improvements before claiming huge-scale support |
| Reproducible standalone packages | Outstanding; include dependencies, build provenance, checksums and instructions |
| Record-list eligibility | External approval required; no guarantee |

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
