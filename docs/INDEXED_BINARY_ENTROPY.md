# v0.90 — indexed binary entropy research

Hypothetical tag 42 is a checkpoint-indexed variant of the tag 40
stored entropy body. It does not change note representation. It
keeps one continuous rANS symbol stream with one coding transition
per original note. No generated notes, note multiplicities or
count-only singleton encoding. Not registered with production GHX.

Payload: <II> stride and tag-40 body size; exact stored tag-40 body
(without its 5-byte outer frame); then a fixed-stride table of <IIB>
rANS state, stream byte offset (including the initial four-byte
state), preceding symbol. The first state is implicit. Each later
checkpoint describes the decoder state immediately BEFORE the note
at ordinal j*stride. Exact table count is floor((rows-1)/stride).
Allowed strides: 256, 1024, 4096. All block and note limits retained.
No generic outer layer over the indexed body: this lets a reader
access the entropy stream without decoding a byte codec first.

After full verification, ordinal i uses divmod(i,stride), one
fixed-size checkpoint read and at most stride rANS transitions.
This is constant bounded work in block row count with fixed stride,
not a single instruction or a global constant-time archive index.
Returning variable-length note bytes remains output-sensitive.
Opening this Python view copies bounded slices, not disk mmap.
Verification uses the independent tag-40 inverse and independently
replays the state checkpoints, compares all index bytes, exact
record extent and model. This first verification is linear and
materializes one bounded raw block. No unverified lookup is allowed.
No claim of cryptographic authenticity; archive hashes are separate.
Future native implementation should avoid copying the entire body
and verify/checkpoint bounded pages with authenticated file identity.

Index bytes alone for 100,000 notes: 3510, 873, 216 for stride
256, 1024, 4096 respectively. This excludes the body and 8-byte
header. Additional cost over the unindexed *stored* tag-40 payload
is 3 bytes plus that index, for the same entropy model. Compare
against the best unindexed payload too (which can use a byte codec).
The benchmark reports complete block-payload bits/note, mean and
worst symbol steps, Python verified lookup time, parse and full
verification time for skewed, uniform, rare and alternating fixtures.
It is not a full archive or native random-access benchmark.
Tests compare source bytes and random/boundary ordinals, reject
malformed and corrupt checkpoints and ineligible singleton input.
CI pending.

The v0.89 production candidate remains on its own branch while
its Linux/Windows gate is queued. This research is on main, does
not merge the production candidate or modify the engine.
