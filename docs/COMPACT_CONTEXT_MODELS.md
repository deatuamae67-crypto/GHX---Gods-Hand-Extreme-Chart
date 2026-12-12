# v0.112 — compact sparse-context metadata (research tag 52)

Tag 52 preserves the tag-51 34-byte header layout, dictionary,
entropy stream and checkpoint grammar. Only the frequency table
representation, its raw/stored lengths and storage mode change.
The tag-51 reader exposes bounded model parsing hooks without
changing its original grammar.

Each context model starts with one u8 mode:
0: tag-51 raw active count and sorted symbol/frequency-minus-one pairs.
1: bitset of active symbols (ceil(k/8) bytes), u8 frequency bit width,
   packed frequency-minus-one values for every active symbol except
   the last, whose frequency is inferred from the sum 65536.
2: u16 active count, packed ascending IDs of width bit_length(k-1),
   then the same frequency width and packed residuals as mode 1.
3: u8 index of an earlier identical model.
4: unused context (no other bytes).
5: bitset of active symbols, uniform normalized frequencies with
   remainder assigned to the lowest active IDs.
6: u8 index of an earlier model with identical active support,
   then frequency width and packed residuals as mode 1.

All packed fields little-endian, zero high padding. Model references
only point backward; they are references to probability metadata,
never to note counts or note sequences. Every note still contributes
one rANS coding transition. An entropy transition does not imply a
nonempty independently delimited codeword per note.

The writer compares four deterministic whole-table strategies
(shortest per table, prefer raw pairs, prefer bitset, prefer packed
IDs), then chooses the smallest stored raw or DEFLATE representation.
This is a bounded heuristic, not exhaustive global optimization.
Raw model expansion is at most contexts*(3+4*k), 262192 bytes at
16 contexts and 4096 keys. The reader parses the model metadata
directly and retains the original stream and checkpoint grammar.
The original dictionary and lookup bounds remain unchanged.
The candidate gate requires a strict payload gain over the paired
tag-51 representation. Full source SHA-256, canonical normalized
models and checkpoint verification plus a cumulative-search inverse
remain mandatory for the verified research view.

## Local validation

Six unittest methods passed (three tag-51 regressions and three
tag-52 tests), including forced coverage of all seven modes,
malformed tables, exact stream/index/model identity, reconstruction,
digest failures and boundary/random lookups. Published blobs match
the locally executed files:
- wide_context_entropy_research.py f277a40583b3a4d106d6935d153926d58769b9c9
- compact_context_models_research.py 96622bc6a9a1bdcc6e4a66f81c19fd00c103eab2
- tests/test_compact_context_models.py 20645364bd20a25a32c78103d2b70d488cf7abf6

Twelve synthetic fixtures of 100000 notes each, stride 4096.
Both contextual orders were transformed and checked against the exact
raw record sequence. The best tag-52 payload per fixture was verified
with 202 boundary/random ordinal queries (2424 total).
Tag-50 and tag-51 baseline values are from the successful prior
Linux CI 48966589399 on identical fixture construction:

| Keys | Fixture | 50 | 51 | 52 | Best |
|---:|---|---:|---:|---:|---:|
|257|uniform|101027|103369|101875|101027|
|257|skewed|3271|3870|3205|3205|
|257|contextual|101031|76539|76147|76147|
|257|order2|98557|77519|76721|76721|
|1024|uniform|128086|136567|130512|128086|
|1024|skewed|6894|8276|6101|6101|
|1024|contextual|128097|104945|103418|103418|
|1024|order2|125667|108336|104388|104388|
|4096|uniform|161194|192855|167818|161194|
|4096|skewed|20808|23536|17075|17075|
|4096|contextual|161215|143799|137100|137100|
|4096|order2|159252|156161|139642|139642|

All sizes are complete research payload bytes, not complete archives.
Tag 52 beats 51 in every measured fixture, and tag 50 in nine of
twelve. Maximum absolute saving versus 51 is 25037 B; largest
relative saving versus 51 is 27.45% (23536 to 17075 B).
In the 1024-key skewed fixture, the compact payload is 0.48808
bits/note. No universal compression guarantee.

## Status

Prior native indexed 48965515455 and native ordinal 48965518589
completed successfully. Tag-51 Windows/Linux comparative workflow
48966589399 passed. Full reference matrix remains pending.
Tag 52 is a local Python prototype; native and GHXO integration
not yet implemented. Full verification remains linear. No production
codec promotion and no engine changes.

Reproduce:
    python -m unittest discover -s tests -p test_compact_context_models.py -v
    PYTHONPATH=tests python compact_context_models_benchmark.py --notes 100000

## v0.113 — native sparse-context integration

The Linux and Windows comparative tag-52 workflow 48967509017 passed.
Its Linux logs reproduce the complete table above at stride 4096:
tag 52 beats tag 51 in all 12 fixtures, and tag 50 in nine. The
largest reduction over tag 51 is 27.45% relative (concentrated
4096-key fixture), or 25037 bytes absolute (uniform 4096 keys).
The uniform fixture still favors tag 50.

Native IndexedEntropyView now dispatches 51 and 52, accepting the
original 34-byte header and bounded raw or DEFLATE model/dictionary
components. It parses all seven tag-52 modes directly, rejecting
invalid support, normalization, backward references, bit padding
and extents. A context may be inactive (zero total) or have one
symbol at frequency 65536. The verifier independently recomputes
the active support and largest-remainder normalization. Inactive
contexts cannot be used to decode a record. The rolling history
is updated for each individual note and checkpoint verification
checks the entire history. The native packed reader supports up to
58-bit sparse checkpoints, including a ninth source byte when a
field is unaligned. Sparse lookup tables use at most 2 MiB of
uint16_t entries, excluding dictionaries, models and other memory;
the previous narrow and order-zero paths are retained.

GHXO v2 now considers 51 and 52 alongside 43..50 and the existing
payload. A tag-52 candidate must strictly beat its paired tag 51;
selection is by full block payload size, not full-file layout.
Both native and Python experimental ordinal readers recognize
the new tags. No production dispatch or release promotion.

Added native cross-language tests with all three wide alphabet sizes,
all strides and both context orders. The deterministic singleton
fixture explicitly includes each key once, then visits two distinct
singleton contexts and leaves other contexts unused. Tests require
coverage of all seven model representations, exact queried bytes,
owned and mapped access, invalid model references, bad digests
and malformed extents. Integrated tests include an actual physical
sparse-context chart and preserve adaptive selection in old fixtures.
No new native test passes are claimed yet. Gates 48968802795,
48968805712 and 48968809232 were queued when inspected; the final
singleton fixture adjustment triggers another native gate.
Full verification is still linear, warm queries bounded by stride,
and cold block misses reverify the selected payload. The earlier
full reference matrix was not yet complete. No engine or fork changes.
