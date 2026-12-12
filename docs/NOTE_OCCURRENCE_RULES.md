# v0.129 — explicit occurrence conformance rules

## Supplied rules and interpretation

The project owner supplied the note-list rules under which THR was
accepted: no note repeating or instruction copying a note multiple
times, even if the engine processes the copies legitimately; every
single note must be individually processed and saved. Regular
compression and highly optimized binary formatting are not excluded.

For GHX, the conservative implementation target is one nonempty
fixed-width binary identifier per source occurrence BEFORE general
byte compression. Equal-valued occurrences already present in the
source remain separate positions; they are not deduplicated as
occurrences. A dictionary may share identical field values but an
individual ID is still written for each occurrence. This is the
project's technical interpretation, not a decision by the list
maintainers or proof that an arbitrary source chart qualifies.

### Normative strict profile requirements

1. Consume source occurrences individually, preserve exact order,
   multiplicity, section and every note field.
2. Serialize one ID per occurrence, with width 1..12 bits in
   GHE4/5/6. Even singleton alphabets use one bit per occurrence.
3. No note-aware run count, repetition opcode, sequence replay,
   generated note pattern, implicit note occurrence, repeated block
   reference or instruction emitting more than one occurrence.
   Headers declare bounds/counts; they are never sufficient to
   reconstruct missing ID bytes.
4. Generic lossless byte compression operates only on the already
   serialized dictionary and packed ID pages. Raw, DEFLATE, zlib,
   bzip2, LZMA2, Zstandard, Brotli and bounded shrinking pairs are
   permitted in this technical profile. Their internal byte-level
   repetition mechanisms are not chart-level repetition commands.
5. The general byte inverse must recover exactly ceil(n*w/8) bytes
   of IDs for each page, with zero padding, valid ID range and
   canonical first-use order. Consume exactly n slots; resolve
   each slot to exactly one note record. Dictionary prefix
   compression and indexes are metadata, not note emitters.
6. Verify record counts, block and global ordered-record SHA-256,
   resource bounds and exact component extents. A verified source
   comparison requires an independently supplied original source,
   not merely self-consistent hashes in the archive.

GHXO v3/v4/v5 restrict the note block tags to {54}, {54,55},
{54,55,56}, respectively. They reject count-only or entropy-only
fallback. Previous GHXO v1/v2 and ordinary production GHX codecs
are not declared conformant by this document. The strict profile
uses only GHE4/5/6. No new wire format or codec is introduced here.
The smallest average compressed size may be less than one bit per
note because byte compression acts jointly on the full explicit
ID stream; this does not assert an individually separable physical
bit interval after compression.

## Executable audit

explicit_occurrence_conformance.OccurrenceScan independently
consumes the packed IDs using a sequential accumulator, without
calling the normal verify, record_at or id_at methods. It shares
the structural parser, dictionary parser and generic byte codecs
with the existing view. It checks every slot, canonical first-use,
block digest, exact bytes and global record digest. Records yielded
before completion are provisional. A successful scan report is
available only after complete consumption. compare_records compares
each occurrence, in order, against an independently supplied
source iterable. The framed packed-ID SHA-256 is domain-separated
with ASCII 'GHX explicit ID pages v1' followed by a zero byte, then
for each page little-endian u32 slot count, u32 width and actual
packed ID bytes (including zero padding). It depends on page
partition and is not a source-independent canonical chart hash.

Audit CLI:
    python audit_explicit_ordinal.py chart.ghxo --check-occurrences
    python audit_explicit_ordinal.py chart.ghxo --source-chart original.json

The source option compares each canonical Psych note record and
chart skeleton against the original JSON in a streaming pass.
It does not compare the whitespace or original JSON spelling byte
for byte. This source comparison is separate from verifying the
archive's embedded digest. No positive source-match result is
reported if no source is supplied. No expanded raw note file is
needed. The existing immutable-file and resource-budget contract
continues to apply.

## Actual local results

26 Python unittest methods passed (22 regressions and four new
occurrence tests). The independent scan tests cover 20012 mixed
records, 100000 identical records, original-source mismatches,
invalid digest/tag/count and a coherently reframed incomplete
single-ID-byte representation claiming 513 occurrences. The
ordinary structural parser accepts the latter outer framing but
the slot-page decoder rejects the insufficient ID bytes.
The new tests explicitly disable the normal verifier, ordinal
lookup and bit extractor during independent comparison.

A 100000-note singleton GHE6 payload measured 50 bytes, with
100000 independently consumed slots, 100000 logical ID bits,
12500 packed ID bytes and two pages. Direct source record
comparison passed. Ordered record SHA-256:
2ee1da435772c690f0c6319e9f3374749b3bb788418620e4ac44df69509ab34d
Framed packed ID SHA-256:
e886fab2f20e9bdcf87a50f169c996ad989cd8daf02fe5236c7675940d9bc337

Existing compiled Linux C++ GHE6 reader tested using every
ordinal (not random samples) for each of three 100000-note
fixtures. Both owned and mapped modes returned the exact full
raw record bytes, for 600000 queries in total:

| Fixture | Notes | Payload bytes | Native queries |
|---|---:|---:|---:|
| identical | 100000 | 50 | 200000 |
| alternating | 100000 | 58 | 200000 |
| rare 17 symbols | 100000 | 412 | 200000 |

The native reader rejected the coherently reframed incomplete
513-occurrence representation without returning a record.
All sizes are synthetic GHE6 payloads, not entire GHXO files.
No new compression rate beyond the previous minimum.

Tested/published blob IDs:
- explicit_occurrence_conformance.py 9fce372271818d7ad56693ac36eddf8a708760f1
- tests/test_explicit_occurrence_conformance.py c492736bb748874f7be9e55819a14c9799501127
- tests/native_occurrence_conformance.py 388299671381be8c6ed5b8961e855c43bf03c6cf

Reproduce:
    python -m unittest discover -s tests -p test_explicit_occurrence_conformance.py -v
    PYTHONPATH=. python tests/native_occurrence_conformance.py build/native/ghx-explicit-id-research-test

The complete-archive original-JSON comparison regression and
Windows/Linux CI are configured, not yet validated locally.
Workflow runs 48987411931, 48987416859 and 48987420542 were
queued when inspected. Earlier physical archive workflows
also remained queued. Full checkout locally remains blocked
by DNS. There is no formal external list approval, no
production codec promotion, and no engine/fork modification.
