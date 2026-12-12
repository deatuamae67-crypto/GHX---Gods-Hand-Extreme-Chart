# v0.114 — small-alphabet sparse context entropy (research tag 53)

Tag 53 is a Python research codec for 2..256 exact first-use record
keys, 16-bit rANS precision and orders 0,1,2,3 (1,4,16,64 contexts).
It uses the tag-51 34-byte header and exact dictionary component;
the model component uses tag-52's seven modes plus mode 7 (one u8
symbol ID with frequency 65536), enabled only for tag 53. The
existing tag-52 defaults and wire grammar remain unchanged.

The index is empty for zero checkpoints, otherwise three columns
(state, byte offset minus four, rolling history). Each starts with
one u8: lower seven bits are width 0..32, top bit denotes a nonzero
u32 minimum. The remaining values are packed unsigned residuals,
little-endian, with zero padding. The writer compares absolute
and minimum-relative forms, including the minimum's cost.
A zero-width column is constant metadata, not a note count.
The reader checks bounds, extent and padding, then recomputes
each checkpoint during complete streaming verification.
Lookup after verification performs at most stride transitions.
Dense byte slot tables occupy at most 4 MiB, and identical model
tables share storage. Model expansion is bounded by 64*(3+4*256)
bytes; dictionary expansion by raw extent, at most 8 MiB.

All input records are processed individually and their exact bytes
and order are checked against the independent cumulative-search
inverse and streaming SHA-256. No run count or note multiplicity
opcode exists. However, a deterministic conditional distribution
can encode a transition with no additional entropy bytes. Therefore
a four-byte stream is the terminal rANS state, not 100000 separate
nonempty physical codewords. This is a joint entropy representation,
not proof of compliance with external record-list rules requiring
physically distinct stored notes. Keep the candidate experimental.

## Local validation

Ten unittest methods passed (four new and six prior regressions),
with 48 new fixture/order/stride configurations, short and ineligible
alphabets, singleton mode, malformed models and checkpoint columns,
exact raw reconstruction, digest rejection, and ordinal queries.
Exact Git blob IDs of tested and published files match:
- compact_context_models_research.py 6728001a82d31ab04747e60065d400c6d1abee2e
- small_sparse_entropy_research.py 0157e8b37c2342b3f3207e66b5e2fd8237bc48dd
- tests/test_small_sparse_entropy.py 0eae520ea69f54a805921d0dfc17bbd18ea1a4c4

Local 100000-record benchmarks, stride 4096, best of four orders,
202 exact ordinal queries per fixture (1212 total); all candidates
checked exact raw reconstruction and source digest:

| Fixture | Order | Models B | Dictionary B | Stream B | Index B | Payload B | Bits/note |
|---|---:|---:|---:|---:|---:|---:|---:|
|binary-rare|0|5|24|125|117|305|0.02440|
|alternating|2|18|24|4|10|90|0.00720|
|order2|3|51|29|4|11|129|0.01032|
|order3|3|51|29|7|95|216|0.01728|
|random64|0|97|151|74995|147|75424|6.03392|
|uniform256|0|314|511|99973|147|100979|8.07832|

All rows include 34-byte header. Complete experimental block
payloads, not archives. Three exact input digests matched prior
Linux CI 48895092006 at the same stride:
- order2: 32eb3fa194cd1b95abd8b84f2888f2a200776b14ac2d57396b13a09025cdbd4f
  prior 240 B (tag 48), new 129 B (46.25% smaller).
- order3: f820f0c4e847cce79519298d582859113f85ef2770e74a670e5bfae8d060504e
  prior 385 B (tag 48), new 216 B (43.90% smaller).
- random64: e4fccf45563de1aa4e1f24cb8e4a37d97c5b8abcc353ee7c16f5234b40d79c30
  prior 75269 B (tag 47) wins over new 75424 B.

Reproduce:
    python -m unittest discover -s tests -p test_small_sparse_entropy.py -v
    PYTHONPATH=tests python small_sparse_entropy_benchmark.py --notes 100000

Prior native indexed workflow 48968802795 passed. Global ordinal
48968805712 and integrated 48968809232 were still queued; full
reference matrix incomplete. New workflow 48970307818 queued.
No tag-53 C++ reader, GHXO integration or production registration.
Full verification remains linear. No engine or fork changes.
